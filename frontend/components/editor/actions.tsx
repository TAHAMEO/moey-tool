"use client";

// The big buttons of the editor (0.11.0). One list for everything: the buttons on the right, the bar under the picture and the search box
// all show what stands here, so whatever the editor can do can be seen, and found by its name.

import {
  AudioLines, Blend, Brush, Camera, Captions, Clapperboard, Copy, Crop, Drum, Eraser, Eye, Film, Focus, Gauge, Image as ImageIcon, Languages, Layers, Maximize2, MessageSquareText, Mic, MousePointerClick, Move, Music, Palette,
  PersonStanding, Ruler, ScanFace, Scissors, ScissorsLineDashed, Shapes, Smile, Snowflake, Sparkles, Sticker, SwitchCamera, Trash2, Type, UserRound, UserRoundX, Volume2, VolumeX, WandSparkles, Waves, ZoomIn, type LucideIcon, BookmarkPlus, LayoutTemplate, Combine, Files, PenTool, Spline, TextCursorInput, Ungroup, ListChecks, CheckCheck } from "lucide-react";
import { api } from "@/lib/api";
import { type Add, fresh } from "./Library";
import { type Doc, type Heard, type Item, type Options, type Track, above, allItems, apartIn, joinedIn, autoZoom, behindThem, change, changeAll, clamp, coverFaces, cutOut, endOf, find, heard, newId, onBeats, place, sourceTime, split, trackOf } from "./model";
import type { Tool } from "./Stage";
import { type Editing, about, factsOf, listen, smart, wordsOf } from "./state";

export type InspectorTab = "main" | "colour" | "effects" | "motion" | "cut" | "sound" | "speed" | "retouch";
export type LibraryTab = "media" | "designs" | "text" | "captions" | "stickers" | "shapes" | "sound" | "layers";
export type PanelName = "" | "export" | "versions" | "crop" | "transition" | "montage" | "ready" | "inside" | "speak" | "translate" | "record" | "keys" | "many" | "finish" | "look";

export type Ctx = {
  editing: Editing; options: Options; time: () => number; picked: string[]; select: (ids: string[]) => void; add: Add; setTool: (t: Tool) => void; seek: (t: number) => void;
  /** Tell in words what is being done; ``signal`` ends when somebody presses Stop. */
  say: (text: string) => void; signal: AbortSignal; toast: (tone: "success" | "error" | "info", text: string) => void;
  inspector: (tab: InspectorTab, group?: string) => void; library: (tab: LibraryTab) => void; panel: (p: PanelName) => void; /** Something that goes on after a click in the picture. */ work: (fn: (c: Ctx) => Promise<void>) => void; choose: (item: string, how?: string) => void;
};
export type Kind = "video" | "image" | "text" | "shape" | "draw" | "adjust" | "audio";
export type Action = {
  id: string; label: string; hint: string; icon: LucideIcon;
  /** Other words somebody may look for it with. */
  words?: string;
  only?: "video" | "picture"; of?: Kind[]; sound?: boolean;
  on?: (it: Item) => boolean;
  /** Only shown for things it can be done with. */
  when?: (it: Item) => boolean;
  run: (c: Ctx, it: Item) => void | Promise<void>;
};

const doc = (c: Ctx) => c.editing.now.current as Doc;
/** Change the thing, and everything else that is chosen and of the same kind. */
const put = (c: Ctx, it: Item, more: Partial<Item>) => c.editing.edit((d) => changeAll(d, c.picked.includes(it.id) ? c.picked.filter((p) => find(d, p)?.type === it.type) : [it.id], (i) => {
  const out: any = { ...i, ...more };
  for (const k of Object.keys(more)) if (out[k] === undefined) delete out[k];
  return out;
}));
const span = (it: Item) => { const a = sourceTime(it, 0), b = sourceTime(it, it.duration); return { start: Math.min(a, b), end: Math.max(a, b) }; };
const speaks = (i: Item) => (i.type === "video" || i.type === "audio") && !i.muted && !i.freeze && !i.reverse && !/^(sfx|music|loop):/.test(i.asset ?? "") && !!factsOf(i.asset)?.has_audio && !i.sound?.duck;
/** Where the last picture ends. */
const seenUntil = (d: Doc) => Math.max(0, ...d.tracks.filter((t) => t.type === "visual" && !t.hidden).flatMap((t) => t.items.map(endOf)));
export const spokenItems = (d: Doc) => d.tracks.filter((t) => !t.muted && !t.hidden).flatMap((t) => t.items).filter((i) => !i.hidden && speaks(i));

/** What is said in these items, listened to first when nobody did yet. */
export async function wordsIn(c: Pick<Ctx, "say" | "signal">, items: Item[], language = "auto"): Promise<Heard[]> {
  await listen(items, language, c.say, c.signal);
  return heard(items, wordsOf);
}

/** Another shape for the whole project: the people stay in the picture. */
export async function reshape(c: Ctx, w: number, h: number) {
  const d = doc(c), filling = allItems(d).filter((i) => (i.type === "video" || i.type === "image") && (i.fit ?? "cover") === "cover" && (i.scale ?? 1) >= 0.98 && !(i.rotate ?? 0) && !/^(icon|background|loop):/.test(i.asset ?? "") && !i.name?.startsWith("In front"));
  if (Math.abs(d.w / d.h - w / h) < 0.01 || !filling.length) { c.editing.edit((x) => ({ ...x, w, h })); return; }
  c.say("Looking where the people are…");
  const r = await smart<{ items: Record<string, Partial<Item> & { faces: boolean }>; w: number; h: number }>({ what: "reframe", doc: d, items: filling.map((i) => i.id).slice(0, 200), w, h }, c.say, c.signal);
  c.editing.edit((x) => ({ ...changeAll(x, Object.keys(r.items), (i) => {
    const { faces: _f, keyframes, ...more } = r.items[i.id], { x: _x, y: _y, scale: _s, ...rest } = i.keyframes ?? {}, all = { ...rest, ...keyframes };
    const out: Item = { ...i, ...more, keyframes: all };
    if (!Object.keys(all).length) delete out.keyframes;
    return out;
  }), w, h }));
  c.toast("success", Object.values(r.items).some((i) => i.faces) ? "New shape, and the people stay in the picture." : "New shape. Drag the video if something else should be in the middle.");
}

export async function cutWords(c: Ctx, items: Item[], which: "um" | "again") {
  const all = await wordsIn(c, items);
  if (!all.length) { c.toast("info", "No speech was found."); return; }
  const { wordSpans } = await import("./model");
  const gone = new Set<number>();
  for (const it of items) {  // every recording for itself: two people don't repeat each other
    const mine = all.map((w, n) => ({ w, n })).filter((x) => x.w.item === it.id);
    if (!mine.length) continue;
    const r = await api<{ um: number[]; again: { words: number[] }[] }>("/editor/spoken", { body: { words: mine.map(({ w }) => ({ text: w.text, start: w.start, end: w.end })) } });
    (which === "um" ? r.um : r.again.flatMap((a) => a.words)).forEach((k) => gone.add(mine[k].n));
  }
  if (!gone.size) { c.toast("info", which === "um" ? "There is no “um” or “uh” in it." : "No sentence was begun twice."); return; }
  const spans = wordSpans(all, gone);
  c.editing.edit((d) => cutOut(d, spans));
  c.toast("success", which === "um" ? `${gone.size} “um”s cut out. Undo brings them back.` : `${spans.length} ${spans.length === 1 ? "failed try" : "failed tries"} cut out, the last one stays. Undo brings them back.`);
}

/** The lowest photo of a picture gets see-through places: then nothing is behind them, not the black of the canvas. */
export const bared = (d: Doc, id: string): Doc => (d.kind === "picture" && d.background.type === "colour" && d.tracks.find((t) => t.type === "visual" && t.items.length)?.items[0].id === id ? { ...d, background: { ...d.background, type: "none" } } : d);

export const ACTIONS: Action[] = [
  // ---------------------------------------------------------------- the picture
  { id: "background", label: "Remove background", hint: "Only the person or thing stays", icon: UserRound, words: "cut out transparent green screen isolate backdrop png hatao piche", of: ["video", "image"], on: (i) => i.cutout === "object" || i.cutout === "person",
    run: async (c, it) => {
      if (it.cutout && it.cutout !== "background") { put(c, it, { cutout: undefined }); return; }
      if (it.type === "video") { put(c, it, { cutout: it.matte ? "object" : "person" }); return; }
      c.say("Cutting it out…");
      await smart({ what: "cutout", asset: it.asset }, c.say, c.signal);
      c.editing.edit((d) => change(bared(d, it.id), it.id, (i) => ({ ...i, cutout: "object" })));
    } },
  { id: "good", label: "Make it look good", hint: "Light and colours, by itself", icon: WandSparkles, words: "auto enhance colour correction grade brighten fix light rang", of: ["video", "image"],
    run: async (c, it) => {
      c.say("Looking at the colours…");
      const r = await api<{ colour: Item["colour"]; why: string[] }>(`/editor/projects/${c.editing.id}/suggest`, { body: { doc: doc(c), item: it.id, t: clamp(c.time() - it.start, 0, it.duration) } });
      c.editing.edit((d) => change(d, it.id, (i) => ({ ...i, colour: r.colour })));
      c.toast("success", r.why.slice(0, 2).join(" ") || "The colours look good now.");
    } },
  { id: "erase", label: "Take something out", hint: "Click a thing or person: it is gone", icon: Eraser, words: "remove object erase delete person magic eraser clean up generative fill heal content aware mitao", of: ["image"], run: (c, it) => c.choose(it.id, "object") },
  { id: "pickout", label: "Cut out by clicking", hint: "Click a thing: only that stays, all through the video", icon: MousePointerClick, words: "roto brush object mask select subject track isolate", of: ["video"], on: (i) => i.cutout === "object" && !!i.matte,
    run: (c, it) => {
      c.toast("info", "Now click the thing in the picture.");
      c.setTool({ kind: "point", item: it.id, done: (x, y) => c.work(async (c) => {
        const s = span(it), t = sourceTime(it, clamp(c.time() - it.start, 0, it.duration));
        const r = await smart<{ matte: Item["matte"] }>({ what: "matte", asset: it.asset, ...s, x, y, t }, c.say, c.signal);
        put(c, it, { matte: r.matte, cutout: "object" });
        c.toast("success", "Cut out. Put anything you like behind it.");
      }) });
    } },
  { id: "blurback", label: "Blur the background", hint: "The person stays sharp", icon: Focus, words: "bokeh portrait mode depth of field dhundla", of: ["video", "image"], on: (i) => !!i.behind,
    run: async (c, it) => {
      if (it.behind) { put(c, it, { behind: undefined }); return; }
      if (it.type === "image") { c.say("Finding the edges…"); await smart({ what: "cutout", asset: it.asset }, c.say, c.signal); }
      put(c, it, { behind: { blur: 45, what: it.type === "image" || it.matte ? "object" : "person" } });
    } },
  { id: "skin", label: "Smooth skin", hint: "Softer skin, eyes and hair stay sharp", icon: Smile, words: "beauty retouch face pimples", of: ["video", "image"], on: (i) => !!i.skin, run: (c, it) => put(c, it, { skin: it.skin ? undefined : 45 }) },
  { id: "faces", label: "Hide faces", hint: "Every face is covered and stays covered", icon: ScanFace, words: "blur face pixelate censor anonymous privacy chehra", of: ["video", "image"],
    run: async (c, it) => {
      const d = doc(c), all = d.kind === "picture" ? [it] : allItems(d).filter((i) => (i.id === it.id || c.picked.includes(i.id) || (i.asset === it.asset && i.name !== "In front of the words")) && (i.type === "video" || i.type === "image") && !i.hidden);
      const covers: Item[] = [];
      let none: unknown = null, most = 0;
      for (const [n, one] of all.entries()) {
        try {
          const r = await smart<{ items: Item[]; faces: number }>({ what: "hide_faces", doc: d, item: one.id, how: "pixelate" }, (t) => c.say(all.length > 1 ? `Clip ${n + 1} of ${all.length}: ${t}` : t), c.signal);
          covers.push(...r.items); most += r.faces;
        } catch (e) { if ((e as { code?: string }).code === "no_face" || /No face was found/.test(String((e as Error).message))) none = e; else throw e; }
      }
      if (!covers.length) throw none;
      c.editing.edit((x) => coverFaces(x, all.map((i) => i.id), covers));
      c.toast("success", all.length > 1 ? `Faces are hidden in ${all.length} pieces of this video. Play it once and look before you post it.` : `${most} ${most === 1 ? "face is" : "faces are"} hidden. Look once before you post it. To show one again, delete its layer.`);
    } },
  { id: "straighten", label: "Straighten", hint: "The horizon flat, no empty corners", icon: Ruler, words: "level horizon crooked rotate tilt seedha", of: ["image"],
    run: async (c, it) => {
      c.say("Looking for the horizon…");
      const r = await api<{ rotate: number; scale: number }>("/editor/straighten", { body: { asset: it.asset, crop: it.crop ?? null } });
      if (!r.rotate) { c.toast("info", "It is straight already. Turn it by hand if you want."); return; }
      put(c, it, { rotate: r.rotate, scale: Math.max(it.scale ?? 1, r.scale * (it.scale ?? 1)) });
      c.toast("success", `Turned by ${Math.abs(r.rotate)}°.`);
    } },
  { id: "redeye", label: "Take red eyes away", hint: "From the flash", icon: Eye, words: "red eye flash", of: ["image"],
    run: async (c, it) => {
      c.say("Looking at the eyes…");
      const r = await api<{ marks: NonNullable<Item["retouch"]>; faces: number }>("/editor/red-eyes", { body: { asset: it.asset } });
      if (!r.marks.length) { c.toast("info", r.faces ? "The eyes aren't red." : "No face was found here."); return; }
      put(c, it, { retouch: [...(it.retouch ?? []), ...r.marks] });
      c.toast("success", "The red is gone.");
    } },
  { id: "larger", label: "Larger and sharper", hint: "Twice the size, with fine detail", icon: Maximize2, words: "upscale enhance resolution 4k hd quality super resolution bada saaf", of: ["image"],
    run: async (c, it) => {
      const r = await smart<{ asset: string; width: number; height: number }>({ what: "larger", asset: it.asset, times: 2 }, c.say, c.signal);
      await about(r.asset);
      put(c, it, { asset: r.asset });
      c.toast("success", `${r.width} × ${r.height} now.`);
    } },
  { id: "sticker", label: "Make a sticker", hint: "Cut out, white edge, shadow", icon: Sticker, words: "outline white border cutout", of: ["image"], on: (i) => i.cutout === "object" && i.outline?.colour === "#FFFFFF",
    run: async (c, it) => {
      if (it.cutout === "object" && it.outline) { put(c, it, { cutout: undefined, outline: undefined, shadow: undefined }); return; }
      await smart({ what: "cutout", asset: it.asset }, c.say, c.signal);
      put(c, it, { cutout: "object", outline: { colour: "#FFFFFF", width: 0.012 }, shadow: { colour: "#000000", opacity: 0.45, blur: 0.02, x: 0, y: 0.01 } });
    } },
  { id: "select", label: "Choose a part", hint: "By clicking, by colour or with a line. Then change only that", icon: MousePointerClick, words: "selection magic wand lasso quick select marquee mask", of: ["image"], run: (c, it) => c.choose(it.id, "object") },
  { id: "clone", label: "Copy from another place", hint: "Paint one part of the photo over another", icon: Copy, words: "clone stamp retouch", of: ["image"], run: (c, it) => { c.select([it.id]); c.inspector("retouch"); c.setTool({ kind: "retouch", mark: "clone", size: 40, soft: 0.4, amount: 100 }); } },
  { id: "crop", label: "Crop", hint: "Only a part of the picture", icon: Crop, words: "cut edges trim frame kaato", of: ["video", "image"], run: (c) => c.panel("crop") },
  { id: "recolour", label: "Black and white", hint: "One click, and one to go back", icon: Blend, words: "grayscale monochrome", of: ["video", "image"], on: (i) => i.colour?.saturation === -100,
    run: (c, it) => { const { saturation: _s, contrast: _c, ...rest } = it.colour ?? {}, off = it.colour?.saturation === -100, next = off ? rest : { ...it.colour, saturation: -100, contrast: 12 }; put(c, it, { colour: Object.keys(next).length ? next : undefined }); } },
  // ---------------------------------------------------------------- the sound
  { id: "voice", label: "Clean the voice", hint: "No noise, clear, always as loud", icon: Mic, words: "noise reduction enhance speech studio sound audio awaz saaf", of: ["video", "audio"], sound: true, on: (i) => !!i.sound?.enhance,
    run: (c, it) => { const { enhance, denoise, compress, ...rest } = it.sound ?? {}; void denoise; void compress; put(c, it, { sound: enhance ? rest : { ...rest, enhance: true, denoise: 45, compress: 35 } }); if (!enhance) c.toast("success", "The voice is cleaned in the finished video. Export a quick look to hear it."); } },
  { id: "apart", label: "Voice and music apart", hint: "Two sounds: keep the one you want", icon: AudioLines, words: "vocal remover karaoke isolate instrumental stem split music hatao", of: ["video", "audio"], sound: true,
    run: async (c, it) => {
      const s = span(it);
      if (it.reverse || it.speed_curve) { c.toast("info", "That doesn't work for a sound that runs backwards or on a speed curve."); return; }
      const r = await smart<{ voice: string; music: string }>({ what: "separate", asset: it.asset, ...s }, c.say, c.signal);
      await Promise.all([about(r.voice), about(r.music)]);
      const one = (asset: string, name: string) => fresh({ type: "audio", asset, name, in: 0, speed: it.speed, duration: it.duration, volume: it.volume, fade_in: it.fade_in, fade_out: it.fade_out }, it.start);
      const v = one(r.voice, "Voice"), m = one(r.music, "Music");
      c.editing.edit((d) => place(it.type === "video" ? change(d, it.id, (i) => ({ ...i, muted: true })) : { ...d, tracks: d.tracks.map((t) => ({ ...t, items: t.items.filter((i) => i.id !== it.id) })) }, [v, m]));
      c.select([m.id]);
      c.toast("success", "The voice and the music are two sounds now. Delete the one you don't want.");
    } },
  { id: "mute", label: "Sound off", hint: "No sound from this", icon: VolumeX, words: "mute silent khamosh", of: ["video", "audio"], sound: true, on: (i) => !!i.muted, run: (c, it) => put(c, it, { muted: it.muted ? undefined : true }) },
  { id: "duck", label: "Quiet while they speak", hint: "For music under a voice", icon: Volume2, words: "ducking background music volume", of: ["audio"], on: (i) => !!i.sound?.duck, run: (c, it) => put(c, it, { sound: { ...it.sound, duck: it.sound?.duck ? undefined : true } }) },
  { id: "fades", label: "Soft start and end", hint: "Fades in and out", icon: Waves, words: "fade", of: ["audio"], on: (i) => !!i.fade_in && !!i.fade_out, run: (c, it) => put(c, it, it.fade_in && it.fade_out ? { fade_in: 0, fade_out: 0 } : { fade_in: Math.min(1, it.duration / 4), fade_out: Math.min(2, it.duration / 3) }) },
  { id: "fitsong", label: "As long as the video", hint: "The song gets shorter or longer, and still ends properly", icon: Ruler, words: "remix music fit length duration extend shorten song loop gaana lamba chhota", only: "video", of: ["audio"], sound: true,
    run: async (c, it) => {
      const want = seenUntil(doc(c)) - it.start;
      if (want < 2) { c.toast("info", "Put a video or photos on the timeline first: the song is then made as long as they are."); return; }
      const file = factsOf(it.asset)?.duration ?? 0; // cut off in the middle isn't an end
      if (Math.abs(want - it.duration) < 0.3 && (!file || Math.abs(file - (it.in ?? 0) - it.duration) < 0.3)) { c.toast("info", "It already ends with the video."); return; }
      const r = await smart<{ asset: string; seconds: number; jumps: number[][] }>({ what: "fit_song", asset: it.asset, seconds: Math.round(want * 1000) / 1000 }, c.say, c.signal);
      await about(r.asset);
      put({ ...c, picked: [] }, it, { asset: r.asset, in: 0, duration: Math.round(Math.min(r.seconds, want) * 1000) / 1000, speed: undefined, speed_curve: undefined, reverse: undefined, fade_out: undefined });
      c.toast("success", r.jumps.length ? "The song is as long as the video now. Listen to it once." : "No clear beat was found, so the song ends softly with the video.");
    } },
  { id: "beats", label: "Mark the beats", hint: "A marker on every beat: cuts catch on to them", icon: Drum, words: "beat detection rhythm auto beat", only: "video", of: ["audio", "video"], sound: true, run: async (c, it) => { const t = await beatTimes(c, it); c.editing.edit((d) => ({ ...d, markers: [...d.markers.filter((m) => m.label !== "Beat"), ...t.slice(0, 400).map((x) => ({ t: x, label: "Beat", colour: "#22D3EE" }))].sort((a, b) => a.t - b.t) })); c.toast("success", `${t.length} beats marked.`); } },
  { id: "tobeat", label: "Cut to the beat", hint: "Every cut of the videos lands on a beat of the music", icon: Drum, words: "beat sync music montage auto cut", only: "video",
    run: async (c) => {
      const d = doc(c), song = allItems(d).filter((i) => i.type === "audio").sort((a, b) => Number(/^music:/.test(b.asset ?? "")) - Number(/^music:/.test(a.asset ?? "")) || Number(!!b.sound?.duck) - Number(!!a.sound?.duck) || b.duration - a.duration)[0];
      if (!song) { c.toast("info", "Add music first: the videos are then cut on its beat."); c.library("sound"); return; }
      const main = d.tracks.find((t) => t.type === "visual" && t.items.some((i) => i.type === "video" || i.type === "image"));
      if (!main || main.items.length < 2) { c.toast("info", "Put a few videos or photos one after the other first."); return; }
      const beats = await beatTimes(c, song);
      c.editing.edit((x) => { const y = onBeats(x, main.items.map((i) => i.id), beats), was = seenUntil(x), end = seenUntil(y);
        // the videos got shorter: the music ends with them
        return end >= was - 0.05 ? y : { ...y, tracks: y.tracks.map((t) => t.type !== "audio" ? t : { ...t, items: t.items.map((i) => endOf(i) < was - 0.3 || i.start > end - 1 || endOf(i) <= end ? i : { ...i, duration: Math.round((end - i.start) * 1000) / 1000, fade_out: Math.max(i.fade_out ?? 0, Math.min(1, (end - i.start) / 4)) }) }) }; });
      c.toast("success", "Every cut is on a beat now.");
    } },
  // ---------------------------------------------------------------- cutting by itself
  { id: "captions", label: "Captions", hint: "Written by themselves, word by word", icon: Captions, words: "subtitles auto transcribe text speech likhai srt", only: "video", run: (c) => c.library("captions") },
  { id: "words", label: "Cut by deleting words", hint: "Read what is said; delete words, and the video is cut", icon: MessageSquareText, words: "text based editing transcript descript script", only: "video", run: (c) => c.library("captions") },
  { id: "pauses", label: "Cut the pauses out", hint: "No more silence between sentences", icon: ScissorsLineDashed, words: "silence remove jump cut gap khamoshi", only: "video", of: ["video", "audio"], sound: true, run: (c, it) => cutPauses(c, [it]) },
  { id: "um", label: "Take the “um”s out", hint: "And the “uh”s", icon: UserRoundX, words: "filler words umm uh hesitation", only: "video", of: ["video", "audio"], sound: true, run: (c, it) => cutWords(c, [it], "um") },
  { id: "again", label: "Failed tries out", hint: "Sentences begun twice: the last try stays", icon: Clapperboard, words: "bad takes retake repeated mistakes", only: "video", of: ["video", "audio"], sound: true, run: (c, it) => cutWords(c, [it], "again") },
  { id: "zooms", label: "Zooms by themselves", hint: "Closer at every new sentence", icon: ZoomIn, words: "auto zoom punch in jump cut talking head", only: "video", of: ["video", "image"], on: (i) => (i.keyframes?.scale?.length ?? 0) > 2,
    run: async (c, it) => {
      if ((it.keyframes?.scale?.length ?? 0) > 2) { c.editing.edit((d) => change(d, it.id, (i) => { const { scale: _s, ...rest } = i.keyframes ?? {}; const o = { ...i, keyframes: rest }; if (!Object.keys(rest).length) delete (o as Item).keyframes; return o; })); return; }
      const said = it.type === "video" && speaks(it) ? await wordsIn(c, [it]) : [];
      c.editing.edit((d) => change(d, it.id, (i) => autoZoom(i, said)));
      c.toast("success", said.length ? "It goes closer and back at the sentences." : "It goes closer and back every few seconds.");
    } },
  { id: "shots", label: "Split at every scene", hint: "A cut where the picture changes", icon: Film, words: "scene detection cut detect shots", only: "video", of: ["video"],
    run: async (c, it) => {
      const s = span(it), r = await smart<{ cuts: number[] }>({ what: "shots", asset: it.asset, ...s }, c.say, c.signal);
      if (!r.cuts.length) { c.toast("info", "It is all one scene."); return; }
      const { onTimeline } = await import("./model");
      c.editing.edit((d) => r.cuts.map((x) => onTimeline(it, x)).sort((a, b) => b - a).reduce((x, t) => split(x, [it.id], t).doc, d));
      c.toast("success", `${r.cuts.length + 1} scenes.`);
    } },
  { id: "slow", label: "Slow motion", hint: "Half the speed, still smooth", icon: Gauge, words: "slowmo speed smooth optical flow dheere", only: "video", of: ["video"], on: (i) => (i.speed ?? 1) < 1 && i.smooth === "flow",
    run: async (c, it) => { const { setSpeed } = await import("./model"); const off = (it.speed ?? 1) < 1; const home = trackOf(doc(c), it.id); c.editing.edit((d) => { const next = { ...setSpeed(it, off ? 1 : 0.5), smooth: off ? "off" : "flow" }, by = next.duration - it.duration; return { ...d, tracks: d.tracks.map((t) => (t.id === home?.id ? { ...t, items: t.items.map((i) => (i.id === it.id ? next : i.start >= endOf(it) - 0.01 ? { ...i, start: i.start + by } : i)) } : t)) }; }); } },
  { id: "steady", label: "Hold it still", hint: "For a shaky camera", icon: Move, words: "stabilize shaky warp stabilizer hilna", only: "video", of: ["video"], on: (i) => !!i.stabilise, run: (c, it) => { put(c, it, { stabilise: it.stabilise ? undefined : 60 }); if (!it.stabilise) c.toast("success", "The finished video is steady. Export a quick look to see it."); } },
  { id: "still", label: "Still picture here", hint: "The video stands still for a moment", icon: Snowflake, words: "freeze frame pause", only: "video", of: ["video"], run: (c, it) => freeze(c, it) },
  { id: "soundout", label: "Sound on its own", hint: "The sound of the video as its own piece", icon: AudioLines, words: "detach audio separate extract unlink", only: "video", of: ["video"], sound: true,
    run: (c, it) => { const a = fresh({ type: "audio", asset: it.asset, in: it.in, speed: it.speed, speed_curve: it.speed_curve, reverse: it.reverse, volume: it.volume, fade_in: it.fade_in, fade_out: it.fade_out, sound: it.sound, duration: it.duration, name: `Sound of ${it.name ?? "video"}` }, it.start); c.editing.edit((d) => place(change(d, it.id, (i) => ({ ...i, muted: true })), [a])); c.select([a.id]); } },
  { id: "cameras", label: "Several cameras", hint: "Choose 2 to 4 recordings of the same moment: they are lined up by their sound, then keys 1 to 4 switch", icon: SwitchCamera, words: "multicam multi camera sync angles audio", only: "video", run: (c) => cameras(c) },
  // ---------------------------------------------------------------- words
  { id: "inside", label: "Photo inside it", hint: "A photo or video is seen only through these letters or this shape", icon: ImageIcon, words: "clipping mask picture inside text fill photo in shape", of: ["text", "shape"], run: (c) => c.panel("inside") },
  { id: "behindthem", label: "Behind the person", hint: "The person stands in front of the words", icon: PersonStanding, words: "text behind subject depth", of: ["text", "shape"],
    run: async (c, it) => {
      const d = doc(c), r = behindThem(d, it.id, clamp(c.time(), it.start, endOf(it) - 0.01));
      if (!r) { c.toast("info", "Put it over a photo or a video with a person first."); return; }
      const front = find(r.doc, r.made)!;
      if (front.type === "image") await smart({ what: "cutout", asset: front.asset }, c.say, c.signal);
      c.editing.edit(() => r.doc);
      c.toast("success", "The person stands in front of it now. Drag the words where they show best.");
    } },
  { id: "readout", label: "Read it aloud", hint: "A voice says these words", icon: Volume2, words: "text to speech voice over tts narrate awaz", only: "video", of: ["text"], run: (c) => c.panel("speak") },
  { id: "translate", label: "Translate", hint: "The captions or words in another language", icon: Languages, words: "language hindi urdu english subtitle tarjuma", only: "video", run: (c) => c.panel("translate") },
  // ---------------------------------------------------------------- several things, shapes of your own (0.12.0)
  { id: "join", label: "Make one of these", hint: "Several clips, words and shapes become one that moves, turns and gets effects as a whole. It can be taken apart again", icon: Combine, words: "compound clip nest merge layers flatten smart object group combine jorna ek", of: ["video", "image", "text", "shape", "draw", "adjust", "audio"], run: (c) => join(c) },
  { id: "takeapart", label: "Take it apart", hint: "Back to the things it was made of", icon: Ungroup, words: "ungroup uncompound unnest open smart object alag", of: ["video", "image", "audio"], when: (i) => !!i.joined,
    run: async (c, it) => {
      c.say("Taking it apart…");
      const r = await smart<{ tracks: Track[] }>({ what: "apart", asset: it.asset }, c.say, c.signal);
      let ids: string[] = [];
      c.editing.edit((d) => { const back = apartIn(d, it, r.tracks); ids = back.ids; return back.doc; });
      c.select(ids);
      c.toast("success", "Everything is on its own again.");
    } },
  { id: "pen", label: "Draw your own shape", hint: "Click point by point, or pull to draw freely", icon: PenTool, words: "pen tool vector path custom shape polygon bezier logo line apni shakal", run: (c) => { c.select([]); c.setTool({ kind: "pen", points: [], round: false }); } },
  { id: "bend", label: "Move its points", hint: "Pull every point of the shape", icon: Spline, words: "edit path direct selection anchor nodes", of: ["shape"], when: (i) => i.shape === "free" && (i.rings ?? []).flat().length <= 80, run: (c, it) => c.setTool({ kind: "bend", item: it.id }) },
  { id: "letters", label: "Change these words", hint: "The words of the Photoshop file, written anew", icon: TextCursorInput, words: "edit text photoshop type layer", of: ["image"], when: (i) => !!i.letters,
    run: (c, it) => { c.editing.edit((d) => change(d, it.id, (i) => { const { asset: _a, letters, fit: _f, scale, name, type: _t, ...rest } = i; void scale; return { ...rest, ...letters, type: "text", scale: 1, name, accent: "#FFD400", spacing: 0 } as Item; })); c.select([it.id]); c.toast("info", "Now they are words. The font is the closest one of ours; choose another on the right."); } },
  { id: "many", label: "The same for many", hint: "This design for a whole pile of photos, or for a list of names: all at once, as a ZIP", icon: Files, words: "batch actions droplet variables data bulk mass certificates product photos hundred sab ek saath", only: "picture", of: ["image", "text"], run: (c, it) => { c.select([it.id]); c.panel("many"); } },
  // ---------------------------------------------------------------- for the whole project
  { id: "finish", label: "Finish it for me", hint: "Pauses and failed tries out, clean voice, good colours, zooms, captions, music: all in one go", icon: CheckCheck, words: "auto edit magic one click everything all complete automatic sab kuch khud bana do", only: "video", run: (c) => c.panel("finish") },
  { id: "look", label: "Look it over", hint: "Finds mistakes before you post: words cut off or hard to read, holes, loud music. One click repairs them", icon: ListChecks, words: "check mistakes errors problems quality control proof review ghalti dekho", run: (c) => c.panel("look") },
  { id: "ready", label: "Templates", hint: "Intro, end screen, quiz, photos on the beat: put in your files and words", icon: LayoutTemplate, words: "template ready made intro outro slideshow birthday sale quote preset capcut namuna", only: "video", run: (c) => c.panel("ready") },
  { id: "keeptemplate", label: "Keep this as a template", hint: "Make it again later with other files and other words", icon: BookmarkPlus, words: "save template preset reuse again own series weekly",
    run: async (c) => { await c.editing.save(); await api(`/editor/projects/${window.location.pathname.split("/").pop()}/template`, { method: "POST" }); c.toast("success", "Kept. It is under “My templates” on the first page of the Editor."); } },
  { id: "montage", label: "Make a video out of my files", hint: "Choose files and music: the best moments, on the beat", icon: Sparkles, words: "auto montage highlight template autocut one click", only: "video", run: (c) => c.panel("montage") },
  { id: "speak", label: "Voice that reads for you", hint: "Write it, choose a voice", icon: Volume2, words: "text to speech tts narration ai voice over", only: "video", run: (c) => c.panel("speak") },
  { id: "record", label: "Record screen, camera or voice", hint: "It lands on the timeline", icon: Camera, words: "screen recorder webcam microphone capture", only: "video", run: (c) => c.panel("record") },
  { id: "music", label: "Add music", hint: "Free to use everywhere", icon: Music, words: "song audio background sound gaana", only: "video", run: (c) => c.library("sound") },
  { id: "text", label: "Add text", hint: "Titles, boxes, neon", icon: Type, words: "title words caption headline likho", run: (c) => c.library("text") },
  { id: "files", label: "Add videos or photos", hint: "From this computer", icon: ImageIcon, words: "import upload media file photo", run: (c) => c.library("media") },
  { id: "designs", label: "Ready designs", hint: "A whole layout with your photo and words", icon: Layers, words: "template thumbnail poster", only: "picture", run: (c) => c.library("designs") },
  { id: "stickers", label: "Stickers and backgrounds", hint: "", icon: Sticker, words: "emoji icon element", run: (c) => c.library("stickers") },
  { id: "shapes", label: "Shapes and drawing", hint: "Arrows, boxes, your own lines", icon: Shapes, words: "arrow circle rectangle line draw", run: (c) => c.library("shapes") },
  { id: "draw", label: "Draw by hand", hint: "With a brush", icon: Brush, words: "paint pen pencil brush", run: (c) => { c.add({ type: "draw", name: "Drawing", duration: 4 }, () => c.setTool({ kind: "draw", colour: "#FF3B30", size: 14, soft: 0.1, opacity: 1, erase: false })); } },
  { id: "adjust", label: "Colours for everything", hint: "One setting over all that lies below", icon: Palette, words: "adjustment layer grade", run: (c) => c.add({ type: "adjust", name: "Colours for all below", colour: { contrast: 10 } }, () => c.inspector("colour")) },
  { id: "layers", label: "Layers", hint: "What lies over what", icon: Layers, words: "order stack front back hide lock", run: (c) => c.library("layers") },
  { id: "delete", label: "Delete", hint: "What is chosen", icon: Trash2, words: "remove hatao", of: ["video", "image", "text", "shape", "draw", "adjust", "audio"], run: (c, it) => { c.editing.edit((d) => ({ ...d, tracks: d.tracks.map((t) => ({ ...t, items: t.items.filter((i) => i.id !== it.id) })) })); c.select([]); } },
  { id: "split", label: "Cut here", hint: "At the white line", icon: Scissors, words: "split razor blade kaat", only: "video", of: ["video", "audio", "image", "text"], run: (c, it) => { let made: string[] = []; c.editing.edit((d) => { const r = split(d, [it.id], c.time()); made = r.made; return r.doc; }); if (made.length) c.select(made); else c.toast("info", "Put the white line inside it first."); } },
];
export const action = (id: string) => ACTIONS.find((a) => a.id === id)!;

async function beatTimes(c: Ctx, it: Item): Promise<number[]> {
  const s = span(it), r = await smart<{ beats: number[] }>({ what: "beats", asset: it.asset, ...s }, c.say, c.signal);
  const { onTimeline } = await import("./model");
  return r.beats.filter((b) => b >= s.start && b <= s.end).map((b) => Math.round(onTimeline(it, b) * 1000) / 1000);
}

/** The stretches in which everybody who is there is quiet. */
function common(from: Item[], spans: number[][]): number[][] {
  const edges = [...new Set(spans.flat())].sort((a, b) => a - b), out: number[][] = [];
  for (let n = 1; n < edges.length; n++) {
    const [a, b] = [edges[n - 1], edges[n]], m = (a + b) / 2, there = from.filter((i) => m > i.start && m < endOf(i)).length;
    if (there && spans.filter(([x, y]) => m > x && m < y).length >= there) { const last = out.at(-1); if (last && Math.abs(last[1] - a) < 1e-6) last[1] = b; else out.push([a, b]); }
  }
  return out;
}

export async function cutPauses(c: Pick<Ctx, "editing" | "say" | "toast">, from: Item[], least = 0.5) {
  const { lengthOf, onTimeline } = await import("./model");
  c.say("Looking for pauses…");
  const spans: number[][] = [];
  for (const i of from) { const { start, end } = span(i); const r = await api<{ pauses: number[][] }>(`/editor/files/${encodeURIComponent(i.asset!)}/pauses?start=${start.toFixed(2)}&end=${end.toFixed(2)}&least=${least}`); spans.push(...r.pauses.map(([x, y]) => [onTimeline(i, x), onTimeline(i, y)])); }
  // a pause of one voice isn't a pause when somebody else speaks in it
  const talking = from.length < 2 ? spans : common(from, spans);
  if (!talking.length) { c.toast("info", "There are no pauses this long."); return; }
  const before = lengthOf(c.editing.now.current!);
  c.editing.edit((d) => cutOut(d, talking));
  c.toast("success", `${talking.length} ${talking.length === 1 ? "pause" : "pauses"} cut out, ${(before - lengthOf(c.editing.now.current!)).toFixed(1)} s shorter. Undo brings them back.`);
}

function freeze(c: Ctx, one: Item) {
  const t = clamp(c.time() - one.start, 0, one.duration), src = sourceTime(one, t);
  c.editing.edit((d) => {
    let x = split(d, [one.id], one.start + t).doc;
    const f = fresh({ type: "video", asset: one.asset, freeze: true, in: src, duration: 1.5, name: "Still picture", fit: one.fit, crop: one.crop, colour: one.colour, muted: true, x: one.x, y: one.y, scale: one.scale }, one.start + t);
    x = { ...x, tracks: x.tracks.map((tr) => (tr.items.some((i) => i.id === one.id) ? { ...tr, items: tr.items.map((i) => (i.start >= one.start + t - 0.01 && (i.id !== one.id || t < 0.02) ? { ...i, start: i.start + 1.5 } : i)) } : tr)) };
    return place(x, [f], x.tracks.find((tr) => tr.items.some((i) => i.id === one.id))?.id);
  });
}

/** 2 to 4 recordings of the same moment: lined up by their sound, one over the other, the best sound under all of them. */
async function cameras(c: Ctx) {
  const d = doc(c), all = allItems(d).filter((i) => i.type === "video" && !i.freeze && !i.reverse && factsOf(i.asset)?.has_audio), mine = all.filter((i) => c.picked.includes(i.id)), cams = (mine.length > 1 ? mine : all).slice(0, 4);
  if (cams.length < 2 || new Set(cams.map((i) => i.asset)).size !== cams.length) { c.toast("info", "Add 2 to 4 recordings of the same moment first, each with sound."); return; }
  const off = [0];
  for (const cam of cams.slice(1)) off.push((await smart<{ offset: number }>({ what: "line_up", one: cams[0].asset, two: cam.asset }, c.say, c.signal)).offset);
  // second 0 of camera n lies at off[n] seconds of the first camera's file; everything is laid out on that clock
  const from = Math.max(...cams.map((i, n) => (i.in ?? 0) + off[n]), ...off, 0), to = Math.min(...cams.map((i, n) => (factsOf(i.asset)?.duration ?? 1e9) + off[n]));
  if (to - from < 1) { c.toast("error", "These recordings don't overlap long enough."); return; }
  const at = Math.min(...cams.map((i) => i.start)), length = Math.round((to - from) * 1000) / 1000;
  const items = cams.map((i, n) => { const o: Item = { ...i, in: Math.round((from - off[n]) * 1000) / 1000, start: at, duration: length, speed: 1, muted: true, group: "cameras", name: `Camera ${n + 1}` }; delete o.speed_curve; delete o.transition; if (n) o.hidden = true; else delete o.hidden; return o; });
  const sound = fresh({ type: "audio", asset: cams[0].asset, in: items[0].in, duration: length, name: "Sound of camera 1" }, at);
  c.editing.edit((x) => {
    const ids = new Set(cams.map((i) => i.id)), rest = x.tracks.map((t) => ({ ...t, items: t.items.filter((i) => !ids.has(i.id)) })).filter((t) => t.items.length || t.type === "audio");
    return place({ ...x, tracks: [...items.map((i, n) => ({ id: newId(), type: "visual" as const, name: `Camera ${n + 1}`, items: [i] })), ...rest] }, [sound]);
  });
  c.select([]);
  c.seek(at);
  c.toast("success", `${cams.length} cameras lined up. Play it and press 1 to ${cams.length} to switch.`);
}

/** Several things made one, on the server; they stay kept with it. */
async function join(c: Ctx) {
  const d = doc(c), ids = c.picked.filter((p) => find(d, p) && !find(d, p)!.hidden);
  if (ids.length < 2) { c.toast("info", "Choose two or more things first: click them with the Shift key held."); return; }
  c.say("Making one of them…");
  const r = await smart<{ item: Partial<Item> & { type: Item["type"] } }>({ what: "join", doc: d, items: ids }, c.say, c.signal);
  const made = fresh({ ...r.item, joined: true }, r.item.start ?? 0);
  c.editing.edit((x) => joinedIn(x, ids, made));
  c.select([made.id]);
  c.toast("success", d.kind === "picture" ? "One layer now. “Take it apart” brings the single ones back." : "One clip now: move it, turn it, give it an effect. “Take it apart” brings the pieces back.");
}

/** The buttons for what is chosen, in the order most people need them. */
export const MENU: Record<string, { title: string; ids: string[] }[]> = {
  "video:": [{ title: "Do it for me", ids: ["finish", "ready", "montage", "captions", "look", "tobeat", "cameras"] }, { title: "Add something", ids: ["files", "text", "music", "speak", "record", "stickers", "shapes", "pen", "adjust"] }],
  "picture:": [{ title: "Start with", ids: ["files", "designs", "text", "stickers", "pen", "shapes", "draw", "adjust", "layers", "look"] }],
  "video:video": [{ title: "Picture", ids: ["background", "good", "pickout", "blurback", "skin", "faces"] }, { title: "Voice and sound", ids: ["voice", "pauses", "um", "again", "apart", "mute"] }, { title: "Cut and movement", ids: ["words", "zooms", "slow", "steady", "still", "shots", "crop", "soundout"] }],
  "video:image": [{ title: "One click", ids: ["background", "good", "erase", "blurback", "larger", "zooms", "sticker", "skin", "faces", "crop"] }],
  "picture:image": [{ title: "One click", ids: ["background", "good", "erase", "blurback", "larger", "straighten", "skin", "redeye", "sticker", "faces", "recolour", "crop"] }, { title: "Only a part of it", ids: ["select", "clone"] }, { title: "For many pictures", ids: ["many"] }],
  "video:audio": [{ title: "One click", ids: ["fitsong", "duck", "fades", "voice", "apart", "beats", "tobeat", "pauses", "mute"] }],
  "video:text": [{ title: "One click", ids: ["behindthem", "inside", "readout", "translate"] }],
  "picture:text": [{ title: "One click", ids: ["behindthem", "inside", "many"] }],
  "video:shape": [{ title: "One click", ids: ["bend", "behindthem", "inside"] }],
  "picture:shape": [{ title: "One click", ids: ["bend", "behindthem", "inside"] }],
};

const fits = (a: Action, d: Doc, it?: Item) => (!a.only || a.only === d.kind) && (!a.when || (!!it && a.when(it))) && (!a.of || (!!it && a.of.includes(it.type as Kind) && (!a.sound || it.type === "audio" || !!factsOf(it.asset)?.has_audio)));

/** What a button is meant for: what is chosen, else what lies on top at this moment, else the only thing there is. */
export function aim(a: Action, d: Doc, picked: string[], t: number): Item | null {
  if (!a.of) return find(d, picked[picked.length - 1]) ?? ({ id: "" } as Item);
  const mine = [...picked].reverse().map((p) => find(d, p)).find((i) => i && fits(a, d, i));
  if (mine) return mine;
  const all = d.tracks.filter((x) => !x.hidden && !x.locked).flatMap((x) => x.items).filter((i) => !i.hidden && !i.locked && !/^(icon|background|loop|sfx):/.test(i.asset ?? "") && fits(a, d, i));
  return all.findLast((i) => d.kind === "picture" || (t >= i.start - 0.001 && t < endOf(i))) ?? (all.length === 1 ? all[0] : null);
}
export const usable = (a: Action, d: Doc) => !a.only || a.only === d.kind;
