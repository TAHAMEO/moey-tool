"use client";

import clsx from "clsx";
import { AlignCenter, AlignLeft, AlignRight, Bold, ChevronUp, Crop, FlipHorizontal2, FlipVertical2, Loader2, Scan, Trash2, Upload, WandSparkles } from "lucide-react";
import { type RefObject, useEffect, useRef, useState } from "react";
import { api, uploadMedia } from "@/lib/api";
import { useToast } from "../toast";
import { type Colour, type Doc, type Item, type Move, type Options, change, clamp, dropKey, find, played, setCurve, setSpeed, setValue, valueAt } from "./model";
import { Check, Chip, Curve, Group, Ink, Pick, Slide, Wheel } from "./fields";
import { retext } from "./Words";
import type { InspectorTab } from "./actions";
import type { Tool } from "./Stage";
import type { Editing } from "./state";

type Props = { editing: Editing; doc: Doc; options: Options; time: number; selected: string[]; tool: Tool; setTool: (t: Tool) => void; textBox: RefObject<HTMLTextAreaElement | null>; onCrop: () => void; onDesign?: () => void; tab: Tab; setTab: (t: Tab) => void };
type Tab = InspectorTab;
const NAMES: Record<Tab, string> = { main: "Basic", colour: "Colour", effects: "Effects", motion: "Movement", cut: "Cut out", sound: "Sound", speed: "Speed", retouch: "Retouch" };
export const TABS: Record<string, Tab[]> = {
  video: ["main", "colour", "effects", "motion", "cut", "speed", "sound"], image: ["main", "colour", "retouch", "effects", "motion", "cut"], text: ["main", "effects", "motion", "cut"], shape: ["main", "effects", "motion", "cut"],
  draw: ["main", "effects", "motion"], adjust: ["main", "colour", "effects"], audio: ["sound", "speed"],
};

export const tabsOf = (it: Item, doc: Doc): Tab[] => TABS[it.type].filter((t) => doc.kind === "video" || (t !== "motion" && t !== "speed"));

export function Inspector(props: Props) {
  const { editing, doc, options, time, selected, tool, setTool, tab, setTab } = props;
  const it = selected.length ? find(doc, selected[selected.length - 1]) : undefined;
  const tabs = it ? tabsOf(it, doc) : [];
  const now = tabs.includes(tab) ? tab : tabs[0];
  if (!it) return <ProjectPanel {...props} />;
  const t = clamp(time - it.start, 0, it.duration), video = doc.kind === "video";
  const edit = (fn: (i: Item) => Item, key?: string) => editing.edit((d) => (selected.length > 1 ? selected.reduce((x, id) => change(x, id, (i) => (i.type === it.type ? fn(i) : i)), d) : change(d, it.id, fn)), key && `${it.id}:${key}`);
  const set = (more: Partial<Item>, key?: string) => edit((i) => { const out: any = { ...i, ...more }; for (const k of Object.keys(more)) if (out[k] === undefined) delete out[k]; return out; }, key);
  const keyed = (prop: string) => { const frames = it.keyframes?.[prop]; const here = !!frames?.some((f) => Math.abs(f.t - t) < 0.02); return { on: !!frames?.length, here, toggle: () => edit((i) => (here ? dropKey(i, prop, t) : setValue(i, prop, valueAt(options, i, prop, t), t, true))) }; };
  const moving = (label: string, prop: string, min: number, max: number, more: { step?: number; rest?: number; unit?: string; times?: number } = {}) => {
    const k = more.times ?? 1;
    return <Slide key={prop} label={label} value={valueAt(options, it, prop, t) * k} min={min} max={max} step={more.step} rest={more.rest} unit={more.unit} onChange={(v) => edit((i) => setValue(i, prop, v / k, t), prop)} keys={video && it.type !== "adjust" ? keyed(prop) : undefined} />;
  };
  const p = { ...props, it, t, edit, set, moving };
  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="inspector">
      <div role="tablist" className="flex shrink-0 flex-wrap gap-x-0.5 border-b border-white/10 px-2 pt-1">
        {tabs.map((x) => <button key={x} type="button" role="tab" aria-selected={x === now} onClick={() => { setTab(x); if (tool.kind !== "select") setTool({ kind: "select" }); }} className={clsx("border-b-2 px-2 py-2 text-[13px] font-medium", x === now ? "border-primary text-white" : "border-transparent text-muted hover:text-white")}>{x === "main" && it.type === "text" ? "Text" : NAMES[x]}</button>)}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto pb-8">
        {selected.length > 1 && <p className="px-3 pt-2 text-[12px] text-faint">{selected.length} things chosen: what you change is changed in all of the same kind.</p>}
        {now === "main" && <Main {...p} />}
        {now === "colour" && <Colours {...p} />}
        {now === "retouch" && <Retouch {...p} />}
        {now === "effects" && <Effects {...p} />}
        {now === "motion" && <Motion {...p} />}
        {now === "cut" && <CutOut {...p} />}
        {now === "speed" && <Speed {...p} />}
        {now === "sound" && <SoundPanel {...p} />}
      </div>
    </div>
  );
}

type Panel = Props & { it: Item; t: number; edit: (fn: (i: Item) => Item, key?: string) => void; set: (more: Partial<Item>, key?: string) => void; moving: (label: string, prop: string, min: number, max: number, more?: { step?: number; rest?: number; unit?: string; times?: number }) => React.ReactNode };

// ------------------------------------------------------------------ the project itself
function ProjectPanel({ editing, doc, options, onDesign, tool, setTool }: Props) {
  const set = (more: Partial<Doc>, key?: string) => editing.edit((d) => ({ ...d, ...more }), key);
  const bg = doc.background, size = options.sizes.find((s) => s.w === doc.w && s.h === doc.h) ?? options.sizes.find((s) => Math.abs(s.w / s.h - doc.w / doc.h) < 0.005);
  void tool;
  return (
    <div className="h-full overflow-y-auto pb-8" data-testid="inspector">
      <Group title={doc.kind === "video" ? "Video" : "Picture"}>
        <div className="mb-2 flex flex-wrap gap-1">{options.sizes.map((s) => <Chip key={s.key} on={size?.key === s.key} onClick={() => set({ w: s.w, h: s.h })}>{s.key}</Chip>)}</div>
        <div className="flex items-center gap-2 text-[12px] text-muted"><span className="w-[92px]">Size in pixels</span><Whole label="Width" value={doc.w} onChange={(w) => set({ w })} />×<Whole label="Height" value={doc.h} onChange={(h) => set({ h })} /></div>
        {doc.kind === "video" && <Pick label="Pictures a second" value={String(doc.fps)} onChange={(v) => set({ fps: Number(v) })} options={["24", "25", "30", "50", "60"].map((k) => ({ key: k, label: k }))} />}
      </Group>
      <Group title="Background">
        <div className="mb-1 flex gap-1">{[["colour", "Colour"], ["blur", "Blurred picture"], ...(doc.kind === "picture" ? [["none", "Nothing (PNG)"]] : [])].map(([k, l]) => <Chip key={k} on={bg.type === k} onClick={() => set({ background: { ...bg, type: k } })}>{l}</Chip>)}</div>
        {bg.type === "colour" && <PaintField label="Colour" value={bg} onChange={(v) => set({ background: { type: bg.type, blur: bg.blur, ...v } }, "bg")} pick={() => setTool({ kind: "pick", done: (c) => set({ background: { ...bg, colour: c, gradient: undefined } }) })} />}
        {bg.type === "blur" && <Slide label="Blur" value={bg.blur} min={0} max={100} rest={60} onChange={(v) => set({ background: { ...bg, blur: v } }, "bg")} />}
      </Group>
      {doc.kind === "video" && <Group title="Sound of everything">
        <Slide label="Loudness" value={doc.master.volume * 100} min={0} max={200} rest={100} unit="%" onChange={(v) => set({ master: { ...doc.master, volume: v / 100 } }, "master")} />
        <Check label="Same loudness as other videos" hint="The finished video gets the loudness YouTube, TikTok and Instagram expect" value={doc.master.even} onChange={(even) => set({ master: { ...doc.master, even } })} />
      </Group>}
      <p className="px-3 pt-3 text-[12px] leading-relaxed text-faint">Click something in the picture{doc.kind === "video" ? " or on the timeline" : ""} to change it. {onDesign && "Ready-made designs are on the left."}</p>
    </div>
  );
}

function Whole({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const done = () => { const v = Math.round(clamp(Number(text) || value, 64, 7680) / 2) * 2; setText(String(v)); if (v !== value) onChange(v); };
  return <input aria-label={label} value={text} inputMode="numeric" onChange={(e) => setText(e.target.value)} onBlur={done} onKeyDown={(e) => e.key === "Enter" && done()} className="h-7 w-16 rounded bg-white/[0.07] px-2 text-text outline-none focus:ring-1 focus:ring-primary" />;
}

function PaintField({ label, value, onChange, pick }: { label: string; value: { colour: string; gradient?: string[]; angle?: number }; onChange: (v: { colour: string; gradient?: string[]; angle?: number }) => void; pick?: () => void }) {
  const g = value.gradient;
  return (
    <div>
      {!g && <Ink label={label} value={value.colour} onChange={(colour) => onChange({ colour })} pick={pick} />}
      {g && g.map((c, i) => <Ink key={i} label={`${label} ${i + 1}`} value={c} onChange={(v) => onChange({ ...value, gradient: g.map((x, k) => (k === i ? v : x)) })} />)}
      {g && <Slide label="Direction" value={value.angle ?? 90} min={0} max={360} rest={90} unit="°" onChange={(angle) => onChange({ ...value, angle })} />}
      <div className="flex gap-1 py-1">
        <Chip on={!!g} onClick={() => onChange(g ? { colour: g[0] } : { colour: value.colour, gradient: [value.colour, "#7C3AED"], angle: 90 })}>Gradient</Chip>
        {g && g.length < 5 && <Chip onClick={() => onChange({ ...value, gradient: [...g, "#FFFFFF"] })}>+ colour</Chip>}
        {g && g.length > 2 && <Chip onClick={() => onChange({ ...value, gradient: g.slice(0, -1) })}>− colour</Chip>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ basic
function Main({ it, set, edit, moving, options, doc, textBox, setTool, onCrop, tool }: Panel) {
  const visual = it.type !== "adjust";
  const pick = (done: (c: string) => void) => () => setTool({ kind: "pick", done });
  return (
    <>
      {it.type === "text" && <TextPanel it={it} set={set} options={options} textBox={textBox} pick={pick} />}
      {it.inside && <Group title={it.type === "text" ? "Photo in the letters" : "Photo in the shape"} action={<Chip onClick={() => set({ inside: undefined })}>Take it out</Chip>}>
        <Slide label="Size" value={it.inside.zoom * 100} min={100} max={800} rest={100} unit="%" onChange={(v) => set({ inside: { ...it.inside!, zoom: v / 100 } }, "inside")} />
        <Slide label="Left – right" value={it.inside.x * 100} min={0} max={100} rest={50} onChange={(v) => set({ inside: { ...it.inside!, x: v / 100 } }, "inside")} />
        <Slide label="Up – down" value={it.inside.y * 100} min={0} max={100} rest={50} onChange={(v) => set({ inside: { ...it.inside!, y: v / 100 } }, "inside")} />
      </Group>}
      {it.type === "shape" && <Group title="Shape">
        <Pick label="Shape" value={it.shape!} onChange={(shape) => set({ shape })} options={options.shapes} />
        <PaintField label="Colour" value={it.fill!} onChange={(fill) => set({ fill }, "fill")} pick={pick((c) => set({ fill: { colour: c } }))} />
        <Check label="Filled" value={it.filled !== false} onChange={(filled) => set({ filled })} />
        {(it.filled === false || ["line", "arrow", "frame", "ring"].includes(it.shape!)) && <Slide label="Thickness" value={(it.thick ?? 0.08) * 100} min={0.5} max={50} step={0.5} rest={8} onChange={(v) => set({ thick: v / 100 }, "thick")} />}
        <Slide label="Round corners" value={(it.radius ?? 0) * 100} min={0} max={100} onChange={(v) => set({ radius: v / 100 }, "radius")} />
        <Slide label="Width" value={(it.w ?? 0.3) * 100} min={0.5} max={200} step={0.5} rest={30} unit="%" onChange={(v) => set({ w: v / 100 }, "w")} />
        <Slide label="Height" value={(it.h ?? 0.2) * 100} min={0.5} max={200} step={0.5} rest={20} unit="%" onChange={(v) => set({ h: v / 100 }, "h")} />
      </Group>}
      {it.type === "draw" && <Brush tool={tool} setTool={setTool} it={it} set={set} />}
      {visual && <Group title="Place and size">
        {moving("Size", "scale", 1, 400, { times: 100, rest: 100, unit: "%" })}
        {moving("Left – right", "x", -50, 150, { times: 100, rest: 50, step: 0.5 })}
        {moving("Up – down", "y", -50, 150, { times: 100, rest: 50, step: 0.5 })}
        {moving("Turn", "rotate", -180, 180, { unit: "°" })}
        <div className="flex flex-wrap items-center gap-1 pt-1">
          <Chip title="Mirror" on={it.flip_h} onClick={() => set({ flip_h: !it.flip_h || undefined })}><FlipHorizontal2 className="size-3.5" /></Chip>
          <Chip title="Upside down" on={it.flip_v} onClick={() => set({ flip_v: !it.flip_v || undefined })}><FlipVertical2 className="size-3.5" /></Chip>
          {[["Left", { x: 0.5 }], ["Middle", { x: 0.5, y: 0.5 }]].slice(1).map(([l, v]) => <Chip key={l as string} onClick={() => edit((i) => { const o = { ...i, ...(v as object) }; if (o.keyframes) { const { x: _x, y: _y, ...rest } = o.keyframes; o.keyframes = rest; } return o; })}>Into the middle</Chip>)}
          {(it.type === "video" || it.type === "image") && <Chip onClick={onCrop} on={!!it.crop}><span className="flex items-center gap-1"><Crop className="size-3.5" />Crop</span></Chip>}
          {(it.type === "video" || it.type === "image") && <Chip on={tool.kind === "corners"} title="Pull the four corners, for example onto a screen" onClick={() => setTool(tool.kind === "corners" ? { kind: "select" } : { kind: "corners" })}><span className="flex items-center gap-1"><Scan className="size-3.5" />Corners</span></Chip>}
          {it.corners && <Chip onClick={() => set({ corners: undefined })}>Corners back</Chip>}
        </div>
        {(it.type === "video" || it.type === "image") && <><Pick label="Fills" value={it.fit ?? "cover"} onChange={(fit) => set({ fit })} options={options.fits} /><Slide label="Round corners" value={(it.radius ?? 0) * 100} min={0} max={100} onChange={(v) => set({ radius: v / 100 || undefined }, "radius")} /></>}
        {it.type !== "text" && it.type !== "draw" && <>{moving("Wider", "stretch_x", 10, 300, { times: 100, rest: 100, unit: "%" })}{moving("Taller", "stretch_y", 10, 300, { times: 100, rest: 100, unit: "%" })}</>}
      </Group>}
      <Group title="Mixing">
        {moving("Opacity", "opacity", 0, 100, { times: 100, rest: 100, unit: "%" })}
        <Pick label="Blend" value={it.blend ?? "normal"} onChange={(blend) => set({ blend })} options={options.blends} />
        {visual && doc.kind === "video" && moving("Blur", "blur", 0, 100)}
      </Group>
      {visual && <Group title="Shadow and outline" start={!!(it.shadow || it.outline)}>
        <Check label="Shadow" value={!!it.shadow} onChange={(on) => set({ shadow: on ? { colour: "#000000", opacity: 0.6, blur: 0.02, x: 0, y: 0.008 } : undefined })} />
        {it.shadow && <>
          <Ink label="Colour" value={it.shadow.colour} onChange={(colour) => set({ shadow: { ...it.shadow!, colour } }, "shadow")} />
          <Slide label="Strength" value={it.shadow.opacity * 100} min={0} max={100} rest={60} onChange={(v) => set({ shadow: { ...it.shadow!, opacity: v / 100 } }, "shadow")} />
          <Slide label="Softness" value={it.shadow.blur * 1000} min={0} max={150} rest={20} onChange={(v) => set({ shadow: { ...it.shadow!, blur: v / 1000 } }, "shadow")} />
          <Slide label="To the side" value={it.shadow.x * 1000} min={-100} max={100} onChange={(v) => set({ shadow: { ...it.shadow!, x: v / 1000 } }, "shadow")} />
          <Slide label="Down" value={it.shadow.y * 1000} min={-100} max={100} rest={8} onChange={(v) => set({ shadow: { ...it.shadow!, y: v / 1000 } }, "shadow")} />
        </>}
        <Check label="Outline around it" value={!!it.outline} onChange={(on) => set({ outline: on ? { colour: "#FFFFFF", width: 0.006 } : undefined })} />
        {it.outline && <><Ink label="Colour" value={it.outline.colour} onChange={(colour) => set({ outline: { ...it.outline!, colour } }, "outline")} /><Slide label="Width" value={it.outline.width * 1000} min={1} max={60} rest={6} onChange={(v) => set({ outline: { ...it.outline!, width: v / 1000 } }, "outline")} /></>}
      </Group>}
    </>
  );
}

export const STYLES: { label: string; look: Partial<Item> }[] = [
  { label: "Plain", look: { fill: { colour: "#FFFFFF" } } },
  { label: "Outline", look: { fill: { colour: "#FFFFFF" }, stroke: { colour: "#000000", width: 0.1 } } },
  { label: "Yellow", look: { fill: { colour: "#FFD400" }, stroke: { colour: "#000000", width: 0.1 } } },
  { label: "Box", look: { fill: { colour: "#000000" }, box: { fill: { colour: "#FFFFFF" }, opacity: 1, pad: 0.3, radius: 0.25, each_line: true, slant: 0 } } },
  { label: "Dark box", look: { fill: { colour: "#FFFFFF" }, box: { fill: { colour: "#000000" }, opacity: 0.7, pad: 0.3, radius: 0.2, each_line: false, slant: 0 } } },
  { label: "Neon", look: { fill: { colour: "#FFFFFF" }, glow: { colour: "#FF2BD6", amount: 80 } } },
  { label: "3D", look: { fill: { colour: "#FFD400" }, depth: { colour: "#B45309", amount: 45, angle: 60 }, stroke: { colour: "#3B1D00", width: 0.05 } } },
  { label: "Fire", look: { fill: { colour: "#FFD400", gradient: ["#FFF27A", "#FF7A00", "#E11D48"], angle: 90 }, stroke: { colour: "#3B0A00", width: 0.07 } } },
  { label: "Chrome", look: { fill: { colour: "#FFFFFF", gradient: ["#FFFFFF", "#94A3B8", "#F8FAFC", "#64748B"], angle: 90 }, stroke: { colour: "#0F172A", width: 0.05 } } },
  { label: "Slanted", look: { fill: { colour: "#FFFFFF" }, box: { fill: { colour: "#E11D48" }, opacity: 1, pad: 0.35, radius: 0, each_line: true, slant: 10 } } },
];

function TextPanel({ it, set, options, textBox, pick }: { it: Item; set: Panel["set"]; options: Options; textBox: RefObject<HTMLTextAreaElement | null>; pick: (done: (c: string) => void) => () => void }) {
  const mark = () => {  // stars around the chosen words: they get the second colour
    const el = textBox.current;
    if (!el) return;
    const [a, b] = [el.selectionStart, el.selectionEnd], text = it.text ?? "", part = text.slice(a, b);
    if (a === b) return;
    set({ text: part.includes("*") ? text.slice(0, a) + part.replaceAll("*", "") + text.slice(b) : `${text.slice(0, a)}*${part.trim()}*${part.endsWith(" ") ? " " : ""}${text.slice(b)}` });
  };
  return (
    <>
      <Group title="Words">
        <textarea ref={textBox} aria-label="Text" value={it.text ?? ""} onChange={(e) => set(it.said ? retext(it, e.target.value) : { text: e.target.value }, "text")} rows={3} className="w-full resize-y rounded-md border border-white/10 bg-black/30 px-2 py-1.5 text-[13px] text-text outline-none focus:border-primary" />
        <div className="flex flex-wrap items-center gap-1 py-1">
          <Chip title="Second colour for the chosen words" onClick={mark}><span className="flex items-center gap-1"><Bold className="size-3.5" />Highlight word</span></Chip>
          {([["left", AlignLeft], ["center", AlignCenter], ["right", AlignRight]] as const).map(([k, Icon]) => <Chip key={k} title={k} on={(it.align ?? "center") === k} onClick={() => set({ align: k })}><Icon className="size-3.5" /></Chip>)}
          <Chip on={it.caps} onClick={() => set({ caps: !it.caps || undefined })}>AA</Chip><Chip on={it.italic} onClick={() => set({ italic: !it.italic || undefined })}><i>I</i></Chip><Chip on={it.underline} onClick={() => set({ underline: !it.underline || undefined })}><u>U</u></Chip>
        </div>
        <Pick label="Font" value={it.font ?? "anton"} onChange={(font) => set({ font })} options={options.fonts} />
        <Slide label="Letter size" value={(it.size ?? 0.08) * 1000} min={10} max={400} rest={80} onChange={(v) => set({ size: v / 1000 }, "size")} />
        <PaintField label="Colour" value={it.fill!} onChange={(fill) => set({ fill }, "fill")} pick={pick((c) => set({ fill: { colour: c } }))} />
        <Ink label="Highlight" value={it.accent ?? "#FFD400"} onChange={(accent) => set({ accent }, "accent")} pick={pick((c) => set({ accent: c }))} />
      </Group>
      {it.said && <Group title="The word that is said"><div className="flex flex-wrap gap-1"><Chip on={!it.lit} onClick={() => set({ lit: undefined })}>Nothing</Chip>{options.lit.map((l) => <Chip key={l.key} on={it.lit === l.key} onClick={() => set({ lit: l.key })}>{l.label}</Chip>)}</div></Group>}
      <Group title="Ready looks"><div className="flex flex-wrap gap-1">{STYLES.map((s) => <Chip key={s.label} onClick={() => set({ stroke: undefined, glow: undefined, depth: undefined, box: undefined, ...structuredClone(s.look) })}>{s.label}</Chip>)}</div></Group>
      <Group title="Lines" start={false}>
        <Slide label="Width" value={(it.width ?? 0.86) * 100} min={5} max={200} rest={86} unit="%" onChange={(v) => set({ width: v / 100 }, "width")} />
        <Slide label="Line distance" value={(it.line ?? 1.05) * 100} min={60} max={250} rest={105} onChange={(v) => set({ line: v / 100 }, "line")} />
        <Slide label="Letter distance" value={(it.spacing ?? 0) * 100} min={-10} max={100} onChange={(v) => set({ spacing: v / 100 }, "spacing")} />
        <Slide label="Bend" value={it.curve ?? 0} min={-360} max={360} unit="°" onChange={(v) => set({ curve: v || undefined }, "curve")} />
      </Group>
      <Group title="Outline, glow, depth, box" start={!!(it.stroke || it.glow || it.depth || it.box)}>
        <Slide label="Outline" value={(it.stroke?.width ?? 0) * 100} min={0} max={50} step={0.5} onChange={(v) => set({ stroke: v ? { colour: it.stroke?.colour ?? "#000000", width: v / 100 } : undefined }, "stroke")} />
        {it.stroke && <Ink label="Outline colour" value={it.stroke.colour} onChange={(colour) => set({ stroke: { ...it.stroke!, colour } }, "stroke")} />}
        <Slide label="Glow" value={it.glow?.amount ?? 0} min={0} max={100} onChange={(v) => set({ glow: v ? { colour: it.glow?.colour ?? "#FFD400", amount: v } : undefined }, "glow")} />
        {it.glow && <Ink label="Glow colour" value={it.glow.colour} onChange={(colour) => set({ glow: { ...it.glow!, colour } }, "glow")} />}
        <Slide label="Depth (3D)" value={it.depth?.amount ?? 0} min={0} max={100} onChange={(v) => set({ depth: v ? { colour: it.depth?.colour ?? "#B45309", angle: it.depth?.angle ?? 60, amount: v } : undefined }, "depth")} />
        {it.depth && <><Ink label="Depth colour" value={it.depth.colour} onChange={(colour) => set({ depth: { ...it.depth!, colour } }, "depth")} /><Slide label="Depth direction" value={it.depth.angle} min={0} max={360} rest={60} unit="°" onChange={(angle) => set({ depth: { ...it.depth!, angle } }, "depth")} /></>}
        <Check label="Box behind the words" value={!!it.box} onChange={(on) => set({ box: on ? { fill: { colour: "#000000" }, opacity: 0.8, pad: 0.3, radius: 0.2, each_line: false, slant: 0 } : undefined })} />
        {it.box && <>
          <PaintField label="Box colour" value={it.box.fill} onChange={(fill) => set({ box: { ...it.box!, fill } }, "box")} />
          <Slide label="Box strength" value={it.box.opacity * 100} min={0} max={100} rest={100} onChange={(v) => set({ box: { ...it.box!, opacity: v / 100 } }, "box")} />
          <Slide label="Box edge" value={it.box.pad * 100} min={0} max={200} rest={30} onChange={(v) => set({ box: { ...it.box!, pad: v / 100 } }, "box")} />
          <Slide label="Box corners" value={it.box.radius * 100} min={0} max={100} rest={20} onChange={(v) => set({ box: { ...it.box!, radius: v / 100 } }, "box")} />
          <Slide label="Box slant" value={it.box.slant} min={-30} max={30} unit="°" onChange={(slant) => set({ box: { ...it.box!, slant } }, "box")} />
          <Check label="A box for every line" value={it.box.each_line} onChange={(each_line) => set({ box: { ...it.box!, each_line } })} />
        </>}
      </Group>
    </>
  );
}

function Brush({ tool, setTool, it, set }: { tool: Tool; setTool: (t: Tool) => void; it: Item; set: Panel["set"] }) {
  const b = tool.kind === "draw" ? tool : { kind: "draw" as const, colour: "#FF3B30", size: 14, soft: 0.1, opacity: 1, erase: false };
  return (
    <Group title="Brush">
      <div className="flex flex-wrap gap-1 pb-1">
        <Chip on={tool.kind === "draw" && !tool.erase} onClick={() => setTool({ ...b, erase: false })}>Draw</Chip><Chip on={tool.kind === "draw" && tool.erase} onClick={() => setTool({ ...b, erase: true })}>Rubber</Chip>
        {tool.kind === "draw" && <Chip onClick={() => setTool({ kind: "select" })}>Done</Chip>}
        {!!it.strokes?.length && <Chip onClick={() => set({ strokes: it.strokes!.slice(0, -1) })}>Last line away</Chip>}
      </div>
      <Ink label="Colour" value={b.colour} onChange={(colour) => setTool({ ...b, colour })} />
      <Slide label="Size" value={b.size} min={1} max={200} rest={14} onChange={(size) => setTool({ ...b, size })} />
      <Slide label="Softness" value={b.soft * 100} min={0} max={100} rest={10} onChange={(v) => setTool({ ...b, soft: v / 100 })} />
      <Slide label="Strength" value={b.opacity * 100} min={5} max={100} rest={100} onChange={(v) => setTool({ ...b, opacity: v / 100 })} />
    </Group>
  );
}

// ------------------------------------------------------------------ colour
const LOOK_TINT = ["#ff5f5f", "#ff9f43", "#ffd93b", "#5fd068", "#43d9d0", "#5b8cff", "#a06bff", "#ff6bd6"];
function Colours({ it, t, edit, set, options, editing, doc, moving, setTool }: Panel) {
  const toast = useToast();
  const c: Colour = it.colour ?? {};
  const [busy, setBusy] = useState("");
  const [why, setWhy] = useState<string[]>([]);
  const [curve, setCurve_] = useState("rgb");
  const [hue, setHue] = useState("red");
  const [group, setGroup] = useState("All");
  const file = useRef<HTMLInputElement>(null);
  const put = (more: Colour, key?: string) => edit((i) => { const next = { ...i.colour, ...more }; for (const k of Object.keys(next)) if (next[k] === undefined || next[k] === 0) delete next[k]; const out = { ...i, colour: next }; if (!Object.keys(next).length) delete (out as Item).colour; return out; }, key);
  const auto = async () => {
    setBusy("auto");
    try {
      const r = await api<{ colour: Colour; why: string[] }>(`/editor/projects/${editing.id}/suggest`, { body: { doc, item: it.id, t } });
      set({ colour: r.colour });
      setWhy(r.why);
    } catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(""); }
  };
  const lut = async (f: File) => {
    setBusy("lut");
    try { const up = await uploadMedia(f, () => undefined); put({ lut: up.asset_id, lut_amount: 100 }); } catch (e) { toast("error", e instanceof Error ? e.message : "That file can't be used."); } finally { setBusy(""); if (file.current) file.current.value = ""; }
  };
  const groups = [["light", "Light"], ["colour", "Colour"], ["detail", "Detail"], ["effects", "Finish"]] as const;
  const looks = options.looks.filter((l) => group === "All" || l.group === group);
  void setTool;
  return (
    <>
      <div className="flex flex-wrap gap-1 px-3 pt-2">
        {it.type !== "adjust" && <button type="button" onClick={auto} disabled={!!busy} className="flex items-center gap-1.5 rounded-md bg-brand px-3 py-1.5 text-[12px] font-medium text-white disabled:opacity-60">{busy === "auto" ? <Loader2 className="size-3.5 animate-spin" /> : <WandSparkles className="size-3.5" />}Make it look good</button>}
        {it.colour && <Chip onClick={() => { set({ colour: undefined }); setWhy([]); }}>As it was</Chip>}
      </div>
      {why.length > 0 && <ul className="mx-3 mt-2 list-disc rounded-md bg-white/[0.05] py-1.5 pl-6 pr-2 text-[12px] leading-relaxed text-muted">{why.map((w) => <li key={w}>{w}</li>)}</ul>}
      <Group title="Ready looks">
        <div className="mb-1.5 flex flex-wrap gap-1">{["All", ...new Set(options.looks.map((l) => l.group))].map((g) => <Chip key={g} on={g === group} onClick={() => setGroup(g)}>{g}</Chip>)}</div>
        <div className="grid grid-cols-3 gap-1">
          <button type="button" onClick={() => put({ look: undefined, look_amount: undefined })} className={clsx("rounded-md border px-1 py-1.5 text-[12px]", !c.look ? "border-primary text-white" : "border-white/10 text-muted")}>None</button>
          {looks.map((l) => <button key={l.key} type="button" onClick={() => put({ look: l.key, look_amount: 100 })} className={clsx("truncate rounded-md border px-1 py-1.5 text-[12px]", c.look === l.key ? "border-primary bg-primary-soft text-white" : "border-white/10 bg-white/[0.04] text-muted hover:text-white")} title={l.label}>{l.label}</button>)}
        </div>
        {c.look && <Slide label="Strength" value={c.look_amount ?? 100} min={0} max={100} rest={100} unit="%" onChange={(v) => put({ look_amount: v || 1 }, "look")} />}
        <input ref={file} type="file" accept=".cube" hidden onChange={(e) => e.target.files?.[0] && void lut(e.target.files[0])} />
        <div className="flex items-center gap-1 pt-1.5"><Chip onClick={() => file.current?.click()}><span className="flex items-center gap-1">{busy === "lut" ? <Loader2 className="size-3.5 animate-spin" /> : <Upload className="size-3.5" />}Own look (.cube)</span></Chip>{c.lut && <Chip onClick={() => put({ lut: undefined, lut_amount: undefined })}>Take it off</Chip>}</div>
        {c.lut && <Slide label="Own look" value={c.lut_amount ?? 100} min={0} max={100} rest={100} unit="%" onChange={(v) => put({ lut_amount: v || 1 }, "lut")} />}
      </Group>
      {groups.map(([g, label]) => <Group key={g} title={label} start={g !== "effects"}>{options.sliders.filter((s) => s.group === g).map((s) => ["exposure", "contrast", "saturation", "temperature"].includes(s.key) && doc.kind === "video" && it.type !== "adjust" ? moving(s.label, s.key, s.min, s.max)
        : <Slide key={s.key} label={s.label} value={c[s.key] ?? 0} min={s.min} max={s.max} onChange={(v) => put({ [s.key]: v }, s.key)} />)}</Group>)}
      <Group title="Curves" start={!!c.curves} action={c.curves?.[curve] && <Chip onClick={() => { const { [curve]: _gone, ...rest } = c.curves; put({ curves: Object.keys(rest).length ? rest : undefined }); }}>Straight</Chip>}>
        <div className="flex flex-wrap gap-1">{options.curves.map((k) => <Chip key={k} on={k === curve} onClick={() => setCurve_(k)}>{{ rgb: "All", red: "Red", green: "Green", blue: "Blue", luma: "Brightness" }[k] ?? k}</Chip>)}</div>
        <Curve points={c.curves?.[curve] ?? []} tint={{ red: "#ff6b6b", green: "#5fe08a", blue: "#6b9bff", luma: "#ffd93b" }[curve] ?? "#ffffff"} onChange={(points) => put({ curves: { ...c.curves, [curve]: points } }, `curve${curve}`)} />
      </Group>
      <Group title="Colour wheels" start={!!c.wheels}>
        <div className="grid grid-cols-2 gap-y-3 py-1">{options.wheels.map((w) => <Wheel key={w} label={{ shadows: "Shadows", midtones: "Midtones", highlights: "Highlights", all: "Everything" }[w] ?? w} value={c.wheels?.[w] ?? {}} onChange={(v) => put({ wheels: { ...c.wheels, [w]: v } }, `wheel${w}`)} />)}</div>
      </Group>
      <Group title="One colour at a time" start={!!c.mixer}>
        <div className="flex gap-1.5 py-1">{options.colours.map((k, i) => <button key={k} type="button" aria-label={k} title={k} aria-pressed={hue === k} onClick={() => setHue(k)} className={clsx("size-6 rounded-full border-2", hue === k ? "border-white" : c.mixer?.[k] ? "border-white/60" : "border-transparent")} style={{ background: LOOK_TINT[i] }} />)}</div>
        {([["h", "Tone"], ["s", "Strength"], ["l", "Brightness"]] as const).map(([k, l]) => <Slide key={k} label={l} value={c.mixer?.[hue]?.[k] ?? 0} min={-100} max={100} onChange={(v) => put({ mixer: { ...c.mixer, [hue]: { ...c.mixer?.[hue], [k]: v } } }, `mix${hue}`)} />)}
      </Group>
    </>
  );
}

function Retouch({ it, set, options, tool, setTool }: Panel) {
  const b = tool.kind === "retouch" ? tool : { kind: "retouch" as const, mark: "heal", size: 40, soft: 0.4, amount: 50 };
  return (
    <Group title="Brushes for photos">
      <p className="pb-2 text-[12px] leading-relaxed text-faint">{b.mark === "clone" ? (b.from ? "Now paint. What stands at the cross is copied to where you paint. Alt + click sets the cross anew." : "First click the place it should be copied from.") : "Choose a brush and paint over the photo. For a whole thing or person use “Take something out” in the simple view: it is better at that."}</p>
      <div className="flex flex-wrap gap-1 pb-1.5">{options.retouch.map((r) => <Chip key={r.key} on={tool.kind === "retouch" && tool.mark === r.key} onClick={() => setTool({ ...b, mark: r.key, from: undefined, ...(r.key === "clone" ? { amount: 100 } : {}) })}>{r.label}</Chip>)}</div>
      <Slide label="Size" value={b.size} min={3} max={300} rest={40} onChange={(size) => setTool({ ...b, size })} />
      <Slide label="Softness" value={b.soft * 100} min={0} max={100} rest={40} onChange={(v) => setTool({ ...b, soft: v / 100 })} />
      {b.mark !== "heal" && <Slide label="Strength" value={b.amount} min={1} max={100} rest={50} onChange={(amount) => setTool({ ...b, amount })} />}
      <div className="flex gap-1 pt-1.5">{tool.kind === "retouch" && <Chip onClick={() => setTool({ kind: "select" })}>Done</Chip>}{!!it.retouch?.length && <><Chip onClick={() => set({ retouch: it.retouch!.slice(0, -1) })}>Last one away</Chip><Chip onClick={() => set({ retouch: undefined })}>All away</Chip></>}</div>
    </Group>
  );
}

// ------------------------------------------------------------------ effects, movement
function Effects({ it, set, options }: Panel) {
  const list = it.effects ?? [];
  const put = (next: typeof list, key?: string) => set({ effects: next.length ? next : undefined }, key);
  return (
    <>
      {list.length > 0 && <Group title="On it">{list.map((e, n) => {
        const o = options.effects.find((x) => x.key === e.type);
        return <div key={`${e.type}${n}`} className="flex items-center gap-1"><div className="min-w-0 flex-1"><Slide label={o?.label ?? e.type} value={e.amount} min={0} max={100} rest={50} onChange={(amount) => put(list.map((x, k) => (k === n ? { ...x, amount } : x)), `fx${n}`)} /></div>
          <button type="button" aria-label="Earlier" disabled={!n} onClick={() => put(list.map((x, k) => (k === n - 1 ? list[n] : k === n ? list[n - 1] : x)))} className="p-0.5 text-muted hover:text-white disabled:opacity-20"><ChevronUp className="size-3" /></button>
          <button type="button" aria-label={`Take ${o?.label} off`} onClick={() => put(list.filter((_, k) => k !== n))} className="p-0.5 text-muted hover:text-danger"><Trash2 className="size-3" /></button></div>;
      })}</Group>}
      {[...new Set(options.effects.map((e) => e.group))].map((g) => <Group key={g} title={g ?? "More"}><div className="flex flex-wrap gap-1">{options.effects.filter((e) => e.group === g).map((e) => <Chip key={e.key} on={list.some((x) => x.type === e.key)} onClick={() => list.length < 12 && put([...list, { type: e.key, amount: 50 }])}>{e.label}</Chip>)}</div></Group>)}
    </>
  );
}

function Motion({ it, t, set, edit, options, doc, setTool }: Panel) {
  const one = (label: string, key: "anim_in" | "anim_out" | "anim_loop", list: { key: string; label: string; words?: boolean }[], length: number) => {
    const m = it[key] as Move | undefined;
    return <Group title={label}>
      <Pick label="Movement" value={m?.type ?? ""} onChange={(type) => set({ [key]: type ? { type, duration: m?.duration ?? length } : undefined })} options={[{ key: "", label: "None" }, ...list.filter((x) => !x.words || it.type === "text")]} />
      {m && <Slide label={key === "anim_loop" ? "One round" : "How long"} value={m.duration} min={0.1} max={key === "anim_loop" ? 6 : Math.max(0.5, Math.min(5, it.duration))} step={0.05} rest={length} unit="s" onChange={(duration) => set({ [key]: { ...m, duration } }, key)} />}
    </Group>;
  };
  const names: Record<string, string> = { x: "Left – right", y: "Up – down", scale: "Size", rotate: "Turn", opacity: "Opacity", blur: "Blur", volume: "Loudness", mask_x: "Mask: left – right", mask_y: "Mask: up – down", mask_w: "Mask: width", mask_h: "Mask: height", mask_rotate: "Mask: turn", stretch_x: "Wider", stretch_y: "Taller", exposure: "Exposure", contrast: "Contrast", saturation: "Saturation", temperature: "Temperature" };
  const frames = Object.entries(it.keyframes ?? {});
  const zoom = (from: number, to: number) => edit((i) => ({ ...i, keyframes: { ...i.keyframes, scale: [{ t: 0, v: (i.scale ?? 1) * from, ease: "smooth" }, { t: Math.round(i.duration * 1e4) / 1e4, v: (i.scale ?? 1) * to, ease: "smooth" }] } }));
  const videos = doc.tracks.some((x) => x.items.some((i) => i.type === "video" && i.id !== it.id && i.start < it.start + it.duration && i.start + i.duration > it.start));
  return (
    <>
      {one("Comes in", "anim_in", options.in, 0.5)}{one("Goes out", "anim_out", options.in, 0.4)}{one("All the time", "anim_loop", options.loop, 1.5)}
      {(it.type === "video" || it.type === "image") && <Group title="Camera"><div className="flex flex-wrap gap-1"><Chip onClick={() => zoom(1, 1.15)}>Slowly closer</Chip><Chip onClick={() => zoom(1.15, 1)}>Slowly away</Chip><Chip onClick={() => edit((i) => { const at = Math.round(clamp(t, 0, Math.max(0, i.duration - 0.2)) * 1e4) / 1e4; return { ...i, keyframes: { ...i.keyframes, scale: [...(at > 0.02 ? [{ t: 0, v: i.scale ?? 1, ease: "hold" }] : []), { t: at, v: i.scale ?? 1, ease: "out" }, { t: Math.round((at + 0.15) * 1e4) / 1e4, v: (i.scale ?? 1) * 1.25, ease: "smooth" }] } }; })}>Quick zoom here</Chip></div></Group>}
      {it.type !== "video" && videos && <Group title="Stay on something"><p className="pb-1.5 text-[12px] leading-relaxed text-faint">Then draw a box around a face or a thing in the video: this stays on it.</p><Chip onClick={() => setTool({ kind: "follow", item: it.id })}>Follow something in the video</Chip></Group>}
      {frames.length > 0 && <Group title="Keyframes">{frames.map(([prop, list]) => <div key={prop} className="pb-2">
        <div className="flex items-center justify-between text-[12px] text-text">{names[prop] ?? prop}<button type="button" onClick={() => edit((i) => { const { [prop]: _gone, ...rest } = i.keyframes ?? {}; return { ...setValue({ ...i, keyframes: undefined }, prop, list[0].v, 0), keyframes: Object.keys(rest).length ? rest : undefined }; })} className="text-[12px] text-muted hover:text-white">all away</button></div>
        {list.length > 24 ? <p className="text-[12px] text-faint">{list.length} keyframes</p> : list.slice(0, -1).map((f, n) => <div key={f.t} className="flex items-center gap-2 text-[12px] text-muted"><span className="w-20 tabular-nums">{f.t.toFixed(2)} → {list[n + 1].t.toFixed(2)}</span>
          <select aria-label="How it goes there" value={f.curve ? "own" : f.ease} onChange={(e) => edit((i) => ({ ...i, keyframes: { ...i.keyframes, [prop]: list.map((x, k) => (k === n ? (e.target.value === "own" ? { ...x, curve: x.curve ?? [0.4, 0, 0.6, 1] } : { t: x.t, v: x.v, ease: e.target.value }) : x)) } }))} className="h-6 flex-1 rounded border border-white/10 bg-[#1a1b2e] px-1 text-text">{options.eases.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}<option value="own">Own curve</option></select>
          {f.curve && <EaseBox value={f.curve} onChange={(curve) => edit((i) => ({ ...i, keyframes: { ...i.keyframes, [prop]: list.map((x, k) => (k === n ? { ...x, curve } : x)) } }), `ease${prop}${n}`)} />}</div>)}
      </div>)}</Group>}
    </>
  );
}

/** The speed graph between two keyframes, as in other editors: two handles. */
function EaseBox({ value, onChange }: { value: number[]; onChange: (v: number[]) => void }) {
  const box = useRef<SVGSVGElement>(null), S = 60;
  const hold = (n: number) => {
    const move = (e: PointerEvent) => { const r = box.current!.getBoundingClientRect(), x = clamp((e.clientX - r.left - 8) / (r.width - 16), 0, 1), y = clamp(1 - (e.clientY - r.top - 14) / (r.height - 28), -0.6, 1.6); onChange(value.map((v, i) => Math.round((i === n * 2 ? x : i === n * 2 + 1 ? y : v) * 100) / 100)); };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const p = (x: number, y: number) => [8 + x * S, 14 + (1 - y) * S], a = p(value[0], value[1]), b = p(value[2], value[3]), s = p(0, 0), e = p(1, 1);
  return <svg ref={box} viewBox={`0 0 ${S + 16} ${S + 28}`} aria-label="Speed graph" className="h-[88px] w-[76px] shrink-0 touch-none rounded bg-black/40"><path d={`M${s} C${a} ${b} ${e}`} fill="none" stroke="#ffd400" strokeWidth={1.5} /><path d={`M${s} L${a} M${e} L${b}`} stroke="#fff6" />{[a, b].map(([x, y], n) => <circle key={n} cx={x} cy={y} r={4} fill="#fff" className="cursor-move" onPointerDown={() => hold(n)} />)}</svg>;
}

// ------------------------------------------------------------------ cut out and masks
function CutOut({ it, set, moving, options, setTool, tool }: Panel) {
  const media = it.type === "video" || it.type === "image", m = it.mask;
  const brush = tool.kind === "mask" ? tool : { kind: "mask" as const, size: 60, soft: 0.4, erase: false };
  return (
    <>
      {media && <Group title="Take the background away">
        <div className="flex flex-wrap gap-1"><Chip on={!it.cutout} onClick={() => set({ cutout: undefined })}>As it is</Chip>{(it.type === "image" || it.matte) && <Chip on={it.cutout === "object"} onClick={() => set({ cutout: "object" })}>{it.matte ? "What was clicked" : "The main thing"}</Chip>}<Chip on={it.cutout === "person"} onClick={() => set({ cutout: "person" })}>Only the person</Chip><Chip on={it.cutout === "background"} onClick={() => set({ cutout: "background" })}>Only the background</Chip></div>
        <Slide label="Blur behind" value={it.behind?.blur ?? 0} min={0} max={100} onChange={(blur) => set({ behind: blur ? { blur, what: it.behind?.what ?? (it.type === "image" || it.matte ? "object" : "person") } : undefined }, "behind")} />
        <Slide label="Smooth skin" value={it.skin ?? 0} min={0} max={100} onChange={(skin) => set({ skin: skin || undefined }, "skin")} />
      </Group>}
      {media && <Group title="Green screen" start={!!it.chroma}>
        <Check label="Make one colour see-through" value={!!it.chroma} onChange={(on) => set({ chroma: on ? { colour: "#00FF00", similar: 40, smooth: 20, spill: 50 } : undefined })} />
        {it.chroma && <>
          <Ink label="Colour" value={it.chroma.colour} onChange={(colour) => set({ chroma: { ...it.chroma!, colour } }, "chroma")} pick={() => { const keep = it.chroma!; set({ chroma: undefined }); setTool({ kind: "pick", done: (colour) => set({ chroma: { ...keep, colour } }) }); }} />
          <Slide label="How much" value={it.chroma.similar} min={0} max={100} rest={40} onChange={(similar) => set({ chroma: { ...it.chroma!, similar } }, "chroma")} />
          <Slide label="Soft edge" value={it.chroma.smooth} min={0} max={100} rest={20} onChange={(smooth) => set({ chroma: { ...it.chroma!, smooth } }, "chroma")} />
          <Slide label="Shine away" value={it.chroma.spill} min={0} max={100} rest={50} onChange={(spill) => set({ chroma: { ...it.chroma!, spill } }, "chroma")} />
        </>}
      </Group>}
      <Group title="Mask">
        <div className="flex flex-wrap gap-1 pb-1"><Chip on={!m} onClick={() => set({ mask: undefined })}>None</Chip>{options.masks.filter((x) => media || !["person", "background"].includes(x.key)).map((x) => <Chip key={x.key} on={m?.shape === x.key} onClick={() => { set({ mask: { x: 0.5, y: 0.5, w: 0.6, h: 0.6, rotate: 0, feather: 0.02, radius: 0, invert: false, ...m, shape: x.key, ...(x.key === "brush" ? { strokes: m?.strokes ?? [] } : {}) } }); if (x.key === "brush") setTool(brush); }}>{x.label}</Chip>)}</div>
        {m?.shape === "brush" && <><p className="pb-1 text-[12px] text-faint">Paint what should stay.</p><div className="flex gap-1 pb-1"><Chip on={tool.kind === "mask" && !tool.erase} onClick={() => setTool({ ...brush, erase: false })}>Paint</Chip><Chip on={tool.kind === "mask" && tool.erase} onClick={() => setTool({ ...brush, erase: true })}>Rubber</Chip>{tool.kind === "mask" && <Chip onClick={() => setTool({ kind: "select" })}>Done</Chip>}</div>
          <Slide label="Size" value={brush.size} min={4} max={300} rest={60} onChange={(size) => setTool({ ...brush, size })} /><Slide label="Softness" value={brush.soft * 100} min={0} max={100} rest={40} onChange={(v) => setTool({ ...brush, soft: v / 100 })} /></>}
        {m && !["brush", "person", "background"].includes(m.shape) && <>
          {moving("Left – right", "mask_x", -50, 150, { times: 100, rest: 50 })}{moving("Up – down", "mask_y", -50, 150, { times: 100, rest: 50 })}{m.shape !== "line" && <>{!["mirror", "gradient"].includes(m.shape) && moving("Width", "mask_w", 1, 200, { times: 100, rest: 60 })}{moving("Height", "mask_h", 1, 200, { times: 100, rest: 60 })}</>}{moving("Turn", "mask_rotate", -180, 180, { unit: "°" })}
          {m.shape === "rect" && <Slide label="Round corners" value={m.radius * 100} min={0} max={100} onChange={(v) => set({ mask: { ...m, radius: v / 100 } }, "mask")} />}
        </>}
        {m && <><Slide label="Soft edge" value={m.feather * 100} min={0} max={100} rest={2} onChange={(v) => set({ mask: { ...m, feather: v / 100 } }, "mask")} /><Check label="The other way round" value={m.invert} onChange={(invert) => set({ mask: { ...m, invert } })} /></>}
      </Group>
    </>
  );
}

// ------------------------------------------------------------------ speed and sound
function Speed({ it, edit, set, options }: Panel) {
  const own = it.speed_curve;
  return (
    <>
      <Group title="Speed">
        {!own && <Slide label="Speed" value={it.speed ?? 1} min={0.1} max={8} step={0.05} rest={1} unit="×" onChange={(v) => edit((i) => setSpeed(i, Math.round(v * 100) / 100), "speed")} />}
        <div className="flex flex-wrap gap-1 py-1">{[0.25, 0.5, 1, 1.5, 2, 4].map((v) => <Chip key={v} on={!own && Math.abs((it.speed ?? 1) - v) < 0.01} onClick={() => edit((i) => setSpeed(i, v))}>{v}×</Chip>)}</div>
        <p className="text-[12px] text-faint">Uses {played(it, it.duration).toFixed(1)} s of the file, lasts {it.duration.toFixed(1)} s.</p>
        {(it.type === "video" || it.type === "audio") && <Check label="Keep the voice as high as it is" value={it.sound?.keep_pitch !== false} onChange={(on) => set({ sound: { ...it.sound, keep_pitch: on ? undefined : false } })} />}
        <Check label="Backwards" value={!!it.reverse} onChange={(on) => set({ reverse: on || undefined })} />
      </Group>
      {it.type === "video" && <>
        <Group title="Speed curve"><div className="flex flex-wrap gap-1"><Chip on={!own} onClick={() => edit((i) => setCurve(i, null))}>None</Chip>{options.speeds.map((s) => <Chip key={s.key} on={JSON.stringify(own) === JSON.stringify(s.curve)} onClick={() => edit((i) => setCurve(i, s.curve))}>{s.label}</Chip>)}</div>
          {own && <Ramp curve={own} onChange={(c) => edit((i) => setCurve(i, c), "ramp")} />}</Group>
        <Group title="Slow motion"><Pick label="Pictures between" value={typeof it.smooth === "string" ? it.smooth : "off"} onChange={(smooth) => set({ smooth })} options={[{ key: "off", label: "None" }, { key: "blend", label: "Mixed" }, { key: "flow", label: "Real slow motion (slower to export)" }]} /></Group>
        <Group title="Shaky video"><Slide label="Hold it still" value={it.stabilise ?? 0} min={0} max={100} unit="%" onChange={(v) => set({ stabilise: v || undefined }, "stabilise")} /></Group>
      </>}
    </>
  );
}

function Ramp({ curve, onChange }: { curve: number[][]; onChange: (c: number[][]) => void }) {
  const box = useRef<SVGSVGElement>(null), W = 240, H = 90;
  const y = (v: number) => H / 2 - (Math.log(v) / Math.log(10)) * (H / 2 - 6), back = (py: number) => clamp(10 ** ((H / 2 - py) / (H / 2 - 6)), 0.1, 10);
  const hold = (n: number) => {
    const move = (e: PointerEvent) => { const r = box.current!.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width), v = back(((e.clientY - r.top) / r.height) * H); onChange(curve.map((p, i) => (i === n ? [n === 0 ? 0 : n === curve.length - 1 ? 1 : clamp(x, curve[n - 1][0] + 0.02, curve[n + 1][0] - 0.02), Math.round(v * 100) / 100] : p))); };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  return <svg ref={box} viewBox={`0 0 ${W} ${H}`} aria-label="Speed curve" className="mt-2 w-full touch-none rounded bg-black/40"
    onDoubleClick={(e) => { const r = box.current!.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, near = curve.findIndex((p) => Math.abs(p[0] - x) < 0.03); if (near > 0 && near < curve.length - 1) onChange(curve.filter((_, i) => i !== near)); else if (near < 0 && curve.length < 24) onChange([...curve, [x, Math.round(back(((e.clientY - r.top) / r.height) * H) * 100) / 100]].sort((a, b) => a[0] - b[0])); }}>
    <line x1={0} x2={W} y1={H / 2} y2={H / 2} stroke="#fff3" /><text x={3} y={H / 2 - 3} fill="#fff8" fontSize={8}>1×</text><text x={3} y={10} fill="#fff8" fontSize={8}>10×</text><text x={3} y={H - 3} fill="#fff8" fontSize={8}>0.1×</text>
    <polyline points={curve.map(([x, v]) => `${x * W},${y(v)}`).join(" ")} fill="none" stroke="#8b7bff" strokeWidth={2} />{curve.map(([x, v], n) => <circle key={n} cx={clamp(x * W, 5, W - 5)} cy={y(v)} r={5} fill="#fff" className="cursor-move" onPointerDown={() => hold(n)} />)}</svg>;
}

function SoundPanel({ it, set, moving, options }: Panel) {
  const s = it.sound ?? {}, put = (more: object, key?: string) => set({ sound: { ...s, ...more } }, key);
  return (
    <>
      <Group title="Loudness">
        {moving("Loudness", "volume", 0, 400, { times: 100, rest: 100, unit: "%" })}
        <Check label="Silent" value={!!it.muted} onChange={(on) => set({ muted: on || undefined })} />
        <Slide label="Fade in" value={it.fade_in ?? 0} min={0} max={Math.min(10, it.duration)} step={0.1} unit="s" onChange={(fade_in) => set({ fade_in }, "fi")} />
        <Slide label="Fade out" value={it.fade_out ?? 0} min={0} max={Math.min(10, it.duration)} step={0.1} unit="s" onChange={(fade_out) => set({ fade_out }, "fo")} />
        <Check label="Quieter while somebody speaks" hint="For music: it steps back under every voice" value={!!s.duck} onChange={(duck) => put({ duck: duck || undefined })} />
      </Group>
      <Group title="Better voice"><Check label="Clear studio voice" value={!!s.enhance} onChange={(on) => put({ enhance: on || undefined })} /><Slide label="Noise away" value={s.denoise ?? 0} min={0} max={100} onChange={(v) => put({ denoise: v }, "denoise")} /><Slide label="Even loudness" value={s.compress ?? 0} min={0} max={100} onChange={(v) => put({ compress: v }, "compress")} /></Group>
      <Group title="Tone"><Slide label="Bass" value={s.bass ?? 0} min={-100} max={100} onChange={(v) => put({ bass: v }, "eq")} /><Slide label="Middle" value={s.mid ?? 0} min={-100} max={100} onChange={(v) => put({ mid: v }, "eq")} /><Slide label="Treble" value={s.treble ?? 0} min={-100} max={100} onChange={(v) => put({ treble: v }, "eq")} /><Slide label="Left – right" value={s.pan ?? 0} min={-100} max={100} onChange={(v) => put({ pan: v }, "pan")} /></Group>
      <Group title="Change the voice"><Pick label="Voice" value={s.voice ?? ""} onChange={(voice) => put({ voice: voice || undefined })} options={[{ key: "", label: "As it is" }, ...options.voices]} /><Slide label="Pitch" value={s.pitch ?? 0} min={-12} max={12} onChange={(v) => put({ pitch: v }, "pitch")} /><Slide label="Echo" value={s.echo ?? 0} min={0} max={100} onChange={(v) => put({ echo: v }, "echo")} /><Slide label="Room" value={s.reverb ?? 0} min={0} max={100} onChange={(v) => put({ reverb: v }, "reverb")} /></Group>
    </>
  );
}
