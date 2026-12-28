"use client";

import clsx from "clsx";
import { Captions as CaptionsIcon, Download, Languages, Loader2, Scissors, Upload } from "lucide-react";
import { type RefObject, useEffect, useMemo, useRef, useState } from "react";
import { type Ctx, cutPauses, spokenItems, wordsIn } from "./actions";
import { Chip, Group, Pick, Slide } from "./fields";
import { type Doc, type Heard, type Item, captionItems, change, changeAll, clock, cutOut, fromSrt, heard, spread, toSrt, withCaptions, wordSpans } from "./model";
import { unheard, useHeard, wordsOf } from "./state";

const LANGUAGES = [["auto", "By itself"], ["en", "English"], ["hi", "Hindi"], ["ur", "Urdu"], ["es", "Spanish"], ["fr", "French"], ["de", "German"], ["pt", "Portuguese"], ["ar", "Arabic"], ["tr", "Turkish"], ["id", "Indonesian"]].map(([key, label]) => ({ key, label }));

/** How captions can look: one click. ``lit``: what happens to the word that is being said. */
export const CAPTION_LOOKS: { key: string; label: string; lit?: string; look: Partial<Item> }[] = [
  { key: "yellow", label: "Yellow word", lit: "colour", look: { font: "montserrat", size: 0.046, caps: true, accent: "#FFD400", stroke: { colour: "#000000", width: 0.14 } } },
  { key: "box", label: "Jumping box", lit: "box", look: { font: "montserrat", size: 0.046, accent: "#7C3AED", stroke: { colour: "#000000", width: 0.08 } } },
  { key: "pop", label: "Word jumps", lit: "pop", look: { font: "anton", size: 0.06, caps: true, accent: "#3BFF6B", stroke: { colour: "#000000", width: 0.1 } } },
  { key: "one", label: "One by one", lit: "one", look: { font: "anton", size: 0.058, caps: true, accent: "#FFD400", stroke: { colour: "#000000", width: 0.1 } } },
  { key: "fill", label: "Fills up", lit: "fill", look: { font: "montserrat", size: 0.046, accent: "#22D3EE", stroke: { colour: "#000000", width: 0.12 } } },
  { key: "underline", label: "Underline", lit: "underline", look: { font: "montserrat", size: 0.044, accent: "#FF4FD8", stroke: { colour: "#000000", width: 0.1 } } },
  { key: "plain", label: "Plain", look: { font: "montserrat", size: 0.045, accent: "#FFD400", stroke: { colour: "#000000", width: 0.12 } } },
  { key: "dark", label: "Dark box", look: { font: "montserrat", size: 0.04, accent: "#FFD400", box: { fill: { colour: "#000000" }, opacity: 0.7, pad: 0.3, radius: 0.2, each_line: false, slant: 0 } } },
];

const count = (text?: string) => (text ?? "").split(/\s+/).filter(Boolean).length;
/** New words in a caption: with as many words as before each keeps its moment, else they are spread over the time. */
export const retext = (i: Item, text: string): Item => ({ ...i, text, ...(i.said ? { said: count(text) === i.said.length ? i.said : spread(text, i.duration) } : {}) });
export const relook = (i: Item, l: (typeof CAPTION_LOOKS)[number]): Item => {
  const { lit: _l, box: _b, caps: _c, stroke: _s, glow: _g, depth: _d, ...rest } = i;
  return { ...rest, ...structuredClone(l.look), fill: { colour: "#FFFFFF" }, said: i.said?.length === count(i.text) ? i.said : spread(i.text ?? "", i.duration), ...(l.lit ? { lit: l.lit } : {}) } as Item;
};

/** Captions for everything that is said; how many, 0 when nobody speaks. */
export async function writeCaptions(c: Ctx, look = "yellow"): Promise<number> {
  const said = await wordsIn(c, spokenItems(c.editing.now.current!)), l = CAPTION_LOOKS.find((x) => x.key === look)!;
  if (!said.length) return 0;
  const items = captionItems(said, 4, { ...l.look, ...(l.lit ? { lit: l.lit } : {}) });
  c.editing.edit((d) => withCaptions(d, items));
  return items.length;
}

export const save = (name: string, text: string) => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" })); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };

export function Words({ work, doc, selected, select, time, seek, playing, title, busy }: {
  work: (fn: (c: Ctx) => Promise<void>) => void; doc: Doc; selected: string[]; select: (ids: string[]) => void; time: number; seek: (t: number) => void; playing: boolean; title: string; busy: boolean;
}) {
  const [language, setLanguage] = useState("auto");
  const [most, setMost] = useState(4);
  const [look, setLook] = useState("yellow");
  const [least, setLeast] = useState(0.5);
  const known = useHeard();
  const spoken = spokenItems(doc), mine = spoken.filter((i) => selected.includes(i.id)), from = mine.length ? mine : spoken;
  const track = doc.tracks.find((t) => t.name === "Captions");
  const file = useRef<HTMLInputElement>(null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const all = useMemo(() => heard(spoken, wordsOf), [doc, known]);
  const waiting = unheard(spoken).length > 0;
  const put = (words: { text: string; start: number; end: number }[], c: Ctx) => {
    const l = CAPTION_LOOKS.find((x) => x.key === look)!, items = captionItems(words, most, { ...l.look, ...(l.lit ? { lit: l.lit } : {}) });
    c.editing.edit((d) => withCaptions(d, items));
    c.select([items[0].id]);
    c.seek(items[0].start + 0.05);
    c.toast("success", `${items.length} captions written. Click another look to change them all.`);
  };
  const write = () => work(async (c) => { const w = await wordsIn(c, from, language); if (!w.length) { c.toast("info", "No speech was found."); return; } put(w, c); });
  const open = (f?: File) => f && work(async (c) => {
    const lines = fromSrt(await f.text());
    if (!lines.length) { c.toast("error", "There are no subtitles in this file. It has to be an .srt or .vtt."); return; }
    const l = CAPTION_LOOKS.find((x) => x.key === look)!;
    const items = lines.map((x) => ({ ...captionItems([{ ...x, text: "x" }], 1, l.look)[0], text: x.text, duration: x.end - x.start, said: spread(x.text, x.end - x.start), ...(l.lit ? { lit: l.lit } : {}) }));
    c.editing.edit((d) => withCaptions(d, items));
    c.toast("success", `${items.length} subtitles opened.`);
  });
  if (!spoken.length && !track?.items.length) return <p className="p-4 text-[13px] leading-relaxed text-muted">Put a video in which somebody speaks on the timeline first. Then the captions are written here with one click, and you can cut the video by deleting words.</p>;
  return (
    <>
      <Group title="Captions with one click">
        <div className="grid grid-cols-2 gap-1.5 pb-2">
          {CAPTION_LOOKS.map((l) => (
            <button key={l.key} type="button" aria-pressed={look === l.key} onClick={() => { setLook(l.key); if (track?.items.length) work(async (c) => c.editing.edit((d) => changeAll(d, track.items.map((i) => i.id), (i) => relook(i, l)))); }}
              className={clsx("rounded-lg border bg-[#2a2b45] px-1 pb-1 pt-2.5 text-center", look === l.key ? "border-primary ring-1 ring-primary" : "border-white/10 hover:border-white/40")}>
              <Sample l={l} /><span className="mt-1.5 block text-[12px] text-muted">{l.label}</span>
            </button>
          ))}
        </div>
        <Pick label="Language" value={language} onChange={setLanguage} options={LANGUAGES} />
        <Slide label="Words at once" value={most} min={1} max={12} rest={4} onChange={setMost} />
        <button type="button" disabled={busy || !from.length} onClick={write} className="mt-2 flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-brand text-[14px] font-semibold text-white disabled:opacity-50">{busy ? <Loader2 className="size-4 animate-spin" /> : <CaptionsIcon className="size-4" />}{track ? "Write them again" : "Write captions"}</button>
        <input ref={file} type="file" hidden accept=".srt,.vtt" onChange={(e) => { open(e.target.files?.[0]); e.target.value = ""; }} />
        <div className="flex flex-wrap gap-1 pt-2">
          <Chip onClick={() => file.current?.click()}><span className="flex items-center gap-1"><Upload className="size-3.5" />Open .srt</span></Chip>
          {!!track?.items.length && <>
            <Chip onClick={() => save(`${title}.srt`, toSrt(track.items))}><span className="flex items-center gap-1"><Download className="size-3.5" />Save .srt</span></Chip>
            <Chip onClick={() => work(async (c) => c.panel("translate"))}><span className="flex items-center gap-1"><Languages className="size-3.5" />Translate</span></Chip>
            <Chip onClick={() => select(track.items.map((i) => i.id))}>Choose all</Chip>
            <Chip onClick={() => work(async (c) => c.editing.edit((d) => ({ ...d, tracks: d.tracks.filter((t) => t.name !== "Captions") })))}>Take them away</Chip>
          </>}
        </div>
      </Group>
      {!!spoken.length && <Group title="Cut by deleting words">
        {waiting && <><p className="pb-2 text-[12px] leading-relaxed text-muted">First the words are written down. Then mark words and delete them: the video is cut there.</p>
          <button type="button" disabled={busy} onClick={() => work(async (c) => { const w = await wordsIn(c, spoken, language); if (!w.length) c.toast("info", "No speech was found."); })} className="flex h-9 w-full items-center justify-center gap-2 rounded-lg border border-white/15 bg-white/[0.06] text-[13px] font-medium hover:border-white/40 disabled:opacity-50">{busy && <Loader2 className="size-4 animate-spin" />}Write down what is said</button></>}
        {all.length > 0 && <Script all={all} work={work} time={time} seek={seek} playing={playing} />}
        <div className="flex flex-wrap gap-1 pt-2">
          <Chip onClick={() => work((c) => cutAll(c, from, "um"))}>Take the “um”s out</Chip>
          <Chip onClick={() => work((c) => cutAll(c, from, "again"))}>Failed tries out</Chip>
          <Chip onClick={() => work((c) => cutPauses(c, from, least))}>Cut the pauses out</Chip>
        </div>
        <Slide label="Pauses over" value={least} min={0.2} max={2} step={0.05} rest={0.5} unit="s" onChange={setLeast} />
        <p className="text-[12px] text-faint">{mine.length ? "Only in what is chosen." : "In everything with speech."}</p>
      </Group>}
      {!!track?.items.length && <Group title="Correct the captions">{track.items.map((i) => <div key={i.id} className="flex items-center gap-1.5 py-0.5"><button type="button" onClick={() => { select([i.id]); seek(i.start + 0.05); }} className="w-11 shrink-0 text-left text-[12px] tabular-nums text-faint hover:text-white">{clock(i.start)}</button><input aria-label={`Caption at ${clock(i.start)}`} value={i.text ?? ""} onChange={(e) => { const text = e.target.value; work(async (c) => c.editing.edit((d) => change(d, i.id, (x) => retext(x, text)), `cap${i.id}`)); }} className="h-8 min-w-0 flex-1 rounded bg-white/[0.06] px-2 text-[13px] text-text outline-none focus:ring-1 focus:ring-primary" /></div>)}</Group>}
    </>
  );
}

async function cutAll(c: Ctx, items: Item[], id: "um" | "again") { const { action } = await import("./actions"); for (const it of items) { const now = c.editing.now.current!.tracks.flatMap((t) => t.items).find((i) => i.id === it.id); if (now) await action(id).run(c, now); } }

function Sample({ l }: { l: (typeof CAPTION_LOOKS)[number] }) {
  const a = l.look.accent!, on: React.CSSProperties = l.lit === "box" ? { background: a, borderRadius: 4, padding: "0 3px" } : l.lit === "underline" ? { boxShadow: `0 2.5px 0 ${a}` } : l.lit === "colour" ? { color: a } : l.lit === "pop" ? { color: a, display: "inline-block", transform: "scale(1.22)" } : {};
  return <span className={clsx("block whitespace-nowrap text-[13px] font-extrabold leading-5 text-white", l.look.caps && "uppercase")} style={{ textShadow: l.look.box ? undefined : "0 0 3px #000, 0 1px 2px #000", ...(l.look.box ? { background: "rgba(0,0,0,.7)", borderRadius: 5, margin: "0 14px" } : {}) }}><span style={l.lit === "fill" ? { color: a } : undefined}>say </span><span style={on}>{l.lit === "fill" ? <span style={{ color: a }}>it</span> : "it"}</span>{l.lit === "one" ? <span className="opacity-25"> now</span> : " now"}</span>;
}

const FILLER = /^(u+m+|u+h+m*|e+r+m*|e+h+|a+h+|h+m+|m+h*m+)[.,…]?$/i;
/** What is said, as text: mark words and they are cut out of the video. */
function Script({ all, work, time, seek, playing }: { all: Heard[]; work: (fn: (c: Ctx) => Promise<void>) => void; time: number; seek: (t: number) => void; playing: boolean }) {
  const box: RefObject<HTMLDivElement | null> = useRef(null);
  const [range, setRange] = useState<[number, number] | null>(null);
  const start = useRef<number | null>(null);
  useEffect(() => setRange(null), [all]);
  useEffect(() => {  // the word that is said now, without drawing the whole text again
    const el = box.current, n = all.findLastIndex((w) => w.start <= time + 0.02), now = el?.querySelector("[data-now]"), next = el?.querySelector(`[data-n="${n}"]`);
    if (now === next) return;
    now?.removeAttribute("data-now"); next?.setAttribute("data-now", "");
    if (playing && next && el) { const a = next.getBoundingClientRect(), b = el.getBoundingClientRect(); if (a.bottom > b.bottom - 8 || a.top < b.top) el.scrollTop += a.top - b.top - 40; }
  }, [time, all, playing]);
  const [lo, hi] = range ? [Math.min(...range), Math.max(...range)] : [-1, -2];
  const cut = () => { if (!range) return; const gone = Array.from({ length: hi - lo + 1 }, (_, k) => lo + k), spans = wordSpans(all, gone), at = spans[0][0]; work(async (c) => { c.editing.edit((d) => cutOut(d, spans)); c.seek(at); c.toast("success", `${gone.length} ${gone.length === 1 ? "word" : "words"} cut out of the video. Undo brings them back.`); }); };
  const at = (e: React.PointerEvent) => { const n = (document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-n]") as HTMLElement | null)?.dataset.n; return n === undefined ? null : Number(n); };
  return (
    <div>
      <div ref={box} tabIndex={0} role="textbox" aria-readonly aria-label="What is said. Mark words and press Delete to cut them out." data-testid="script"
        className="max-h-64 cursor-text touch-none select-none overflow-y-auto rounded-lg border border-white/10 bg-black/30 p-2.5 text-[14px] leading-7 text-text outline-none focus:border-primary [&_[data-now]]:text-[#ffd400]"
        onPointerDown={(e) => { const n = at(e); if (n === null) { setRange(null); return; } start.current = n; setRange(e.shiftKey && range ? [range[0], n] : [n, n]); seek(all[n].start); (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId); }}
        onPointerMove={(e) => { if (start.current === null) return; const n = at(e); if (n !== null) setRange([start.current, n]); }} onPointerUp={() => { start.current = null; }}
        onKeyDown={(e) => { if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); e.stopPropagation(); cut(); } if (e.key === "Escape") { e.stopPropagation(); setRange(null); } }}>
        {all.map((w, n) => <span key={`${w.item}${w.n}`}><span data-n={n} title={clock(w.start)} className={clsx("rounded px-0.5", n >= lo && n <= hi ? "bg-primary text-black line-through" : FILLER.test(w.text) && "bg-warning/25 text-warning")}>{w.text}</span>{all[n + 1] && all[n + 1].start - w.end > 0.9 ? <span className="mx-1 rounded bg-white/10 px-1 text-[11px] text-faint" title="A pause">{(all[n + 1].start - w.end).toFixed(1)} s</span> : " "}</span>)}
      </div>
      <button type="button" disabled={!range} onClick={cut} className="mt-2 flex h-9 w-full items-center justify-center gap-2 rounded-lg bg-brand text-[13px] font-medium text-white disabled:bg-none disabled:bg-white/[0.06] disabled:text-faint"><Scissors className="size-4" />{range ? `Cut ${hi - lo + 1} ${hi === lo ? "word" : "words"} out of the video` : "Mark the words you don't want"}</button>
    </div>
  );
}
