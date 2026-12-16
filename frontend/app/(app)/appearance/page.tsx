"use client";

import clsx from "clsx";
import { CalendarClock, Brain, Check, Clapperboard, GraduationCap, Palette, RotateCcw, type LucideIcon } from "lucide-react";
import { useRef, type CSSProperties, type ReactNode } from "react";
import { NavIcon } from "@/components/theme/NavIcon";
import { WallpaperSection } from "@/components/theme/WallpaperSection";
import { Button, Card, PageHeader } from "@/components/ui";
import {
  DEFAULT_APPEARANCE, useAppearance, type FontChoice, type IconStyle, type Motion, type Visual,
} from "@/lib/appearance";

/* ------------------------------------------------------------------ the choices */

type Look = {
  id: Visual; name: string; line: string;
  bg: string; glows: [string, string, string]; ink: [string, string]; brand: [string, string, string];
};

const STYLES: Look[] = [
  { id: "clipforge", name: "ClipForge", line: "The original: a dark sidebar, glass cards and soft rounded corners in indigo to magenta.",
    bg: "#f5f5fa", glows: ["rgba(91,71,224,.38)", "rgba(192,38,211,.28)", "rgba(14,165,233,.2)"],
    ink: ["#12132b", "#0b0b18"], brand: ["#5b47e0", "#7c3aed", "#c026d3"] },
  { id: "spatial", name: "Spatial", line: "Apple Vision Pro: a floating frosted sidebar, very round glass cards and pill buttons.",
    bg: "#eceff5", glows: ["rgba(10,132,255,.5)", "rgba(191,90,242,.38)", "rgba(255,176,110,.5)"],
    ink: ["#1c2131", "#0e1118"], brand: ["#0a6cdf", "#5e5ce6", "#a43fd6"] },
  { id: "aurora", name: "Aurora", line: "Northern lights: a full-colour sidebar, cards with a glowing gradient edge, gradient headings.",
    bg: "#f6f5fb", glows: ["rgba(99,91,255,.6)", "rgba(255,105,180,.55)", "rgba(0,212,255,.55)"],
    ink: ["#16133b", "#0a0a1c"], brand: ["#4f46e5", "#7c3aed", "#c026d3"] },
];

/** 0.7.20: designs that change the layout itself, not only the colours. */
const DESIGNS: { id: Visual; name: string; line: string }[] = [
  { id: "glass", name: "Liquid Glass", line: "Everything is frosted glass over a colourful wallpaper: a floating glass menu, glass cards and pill buttons." },
  { id: "studio", name: "Studio", line: "A dark pro editor: the menu becomes a bar across the top, dense square panels and orange accents." },
  { id: "minimal", name: "Minimal", line: "Clean and neutral like Apple Notes: a slim icon rail instead of the menu, white cards, black buttons, no glow." },
  { id: "macos", name: "macOS style", line: "Like a Mac app: window buttons, a frosted grey sidebar, the system font, system blue and soft Mac shadows." },
  { id: "fluent", name: "Windows 11", line: "Like Windows 11 Fluent: a Mica background, Segoe UI, square-ish controls and the blue accent bar." },
  { id: "terminal", name: "Terminal", line: "A green-on-black hacker console: monospace everywhere, dashed outlines, glowing text and scan lines." },
];

/** A small picture of a design's layout. */
function DesignSwatch({ id }: { id: Visual }) {
  if (id === "studio") {
    return (
      <div aria-hidden className="relative h-36 overflow-hidden rounded-xl border border-border bg-[#0b0c10]">
        <div className="flex h-7 items-center gap-1.5 border-b border-[#262a34] bg-[#101217] px-2">
          <span className="size-3 rounded-sm bg-[#ff7a1a]" />
          {[28, 22, 30, 18, 24].map((w, i) => <span key={i} className="h-1.5 rounded-sm" style={{ width: w, background: i === 1 ? "#ff7a1a" : "#3a3f4b" }} />)}
        </div>
        <div className="grid grid-cols-3 gap-1.5 p-2">
          {[0, 1, 2, 3, 4, 5].map((i) => <span key={i} className="h-11 rounded-[3px] border border-[#262a34] bg-[#14161c]" />)}
        </div>
      </div>
    );
  }
  if (id === "macos" || id === "fluent" || id === "terminal") {
    const t = {
      macos: { bg: "#ececec", side: "rgba(228,228,233,.95)", card: "bg-white rounded-lg shadow-sm border border-black/10", btn: "#007aff", bar: "#007aff", dots: true },
      fluent: { bg: "#f3f3f3", side: "#eef0f4", card: "bg-[#fbfbfb] rounded-md border border-black/10", btn: "#005fb8", bar: "#005fb8", dots: false },
      terminal: { bg: "#050805", side: "#030603", card: "bg-[#0a100a] border border-dashed border-[#1f5a2a]", btn: "#33ff66", bar: "#33ff66", dots: false },
    }[id];
    return (
      <div aria-hidden className="relative flex h-36 overflow-hidden rounded-xl border border-border" style={{ background: t.bg }}>
        <div className="flex w-[26%] flex-col gap-1.5 p-2" style={{ background: t.side }}>
          {t.dots && <span className="mb-1 flex gap-1">{["#ff5f57", "#febc2e", "#28c840"].map((c) => <span key={c} className="size-1.5 rounded-full" style={{ background: c }} />)}</span>}
          {[0, 1, 2, 3].map((i) => <span key={i} className="h-1.5 rounded-sm" style={{ background: i === 1 ? t.bar : id === "terminal" ? "#1f5a2a" : "rgba(0,0,0,.15)" }} />)}
        </div>
        <div className="flex flex-1 flex-col gap-2 p-3">
          <span className={clsx("h-2.5 w-1/2", id === "terminal" ? "bg-[#33ff66]" : "rounded bg-black/60")} />
          <span className={clsx("flex-1", t.card)} />
          <span className={clsx("h-5 w-16 self-end", id === "terminal" ? "" : "rounded-md")} style={{ background: t.btn }} />
        </div>
      </div>
    );
  }
  if (id === "minimal") {
    return (
      <div aria-hidden className="relative flex h-36 overflow-hidden rounded-xl border border-border bg-[#fafafa]">
        <div className="flex w-7 flex-col items-center gap-2 border-r border-[#e4e4e7] bg-white py-2">
          {[0, 1, 2, 3, 4].map((i) => <span key={i} className={clsx("size-2.5 rounded-[3px]", i === 1 ? "bg-[#18181b]" : "bg-[#d4d4d8]")} />)}
        </div>
        <div className="flex flex-1 flex-col gap-2 p-3">
          <span className="h-2.5 w-1/2 rounded bg-[#18181b]" />
          <span className="flex-1 rounded-lg border border-[#e4e4e7] bg-white" />
          <span className="h-5 w-16 self-end rounded-md bg-[#18181b]" />
        </div>
      </div>
    );
  }
  return (
    <div aria-hidden className="relative h-36 overflow-hidden rounded-xl border border-border"
      style={{ background: "radial-gradient(50% 60% at 15% 20%, rgba(43,107,255,.7), transparent 70%), radial-gradient(45% 55% at 85% 15%, rgba(255,95,162,.6), transparent 70%), radial-gradient(60% 50% at 60% 100%, rgba(0,210,190,.6), transparent 70%), #e9ecf7" }}>
      <div className="absolute inset-y-2 left-2 flex w-[24%] flex-col gap-1.5 rounded-2xl border border-white/70 bg-white/40 p-2 backdrop-blur-md">
        {[0, 1, 2, 3].map((i) => <span key={i} className={clsx("h-1.5 rounded-full", i === 1 ? "bg-[#2b6bff]" : "bg-black/15")} />)}
      </div>
      <div className="absolute bottom-2 left-[32%] right-2 top-2 flex flex-col gap-2">
        <span className="flex-1 rounded-2xl border border-white/75 bg-white/45 backdrop-blur-md" />
        <span className="h-5 w-16 self-end rounded-full bg-[#2b6bff]" />
      </div>
    </div>
  );
}

const MOODS: (Look & { mood: string })[] = [
  { id: "rise", name: "Hopeful", mood: "Feeling low", line: "Calm paper: a light warm sidebar, borderless cards with soft shadows and gentle type. A sunrise rises from below.",
    bg: "#eef1f8", glows: ["rgba(59,91,219,.5)", "rgba(120,100,220,.3)", "rgba(255,146,72,.7)"],
    ink: ["#141b38", "#0a0e1f"], brand: ["#364fc7", "#4c6ef5", "#d9480f"] },
  { id: "ignite", name: "Fired up", mood: "Motivated", line: "Bold and editorial: square corners, thick outlines, hard shadows and uppercase headings in fire colours.",
    bg: "#fbf6f2", glows: ["rgba(255,94,0,.5)", "rgba(224,49,49,.4)", "rgba(255,190,60,.55)"],
    ink: ["#2a1208", "#140906"], brand: ["#c2255c", "#e03131", "#d9480f"] },
  { id: "sunshine", name: "Sunshine", mood: "Happy", line: "Playful: a sunny sidebar, bubbly round cards, pill buttons and round icons.",
    bg: "#fffaf3", glows: ["rgba(255,196,40,.65)", "rgba(255,105,180,.5)", "rgba(52,211,153,.5)"],
    ink: ["#2a1022", "#150a12"], brand: ["#db2777", "#ea580c", "#c2410c"] },
];

const PRESETS = [
  { name: "Ocean", main: "#0a84ff", glow: "#30d5c8" },
  { name: "Rose", main: "#e11d48", glow: "#f59e0b" },
  { name: "Forest", main: "#15803d", glow: "#a3e635" },
  { name: "Midnight", main: "#6366f1", glow: "#ec4899" },
  { name: "Graphite", main: "#52525b", glow: "#a1a1aa" },
];

const ICONS: { id: IconStyle; name: string; line: string; tag?: string }[] = [
  { id: "tiles", name: "Colour tiles", line: "Like iPhone and Mac Settings: every page has its own colour.", tag: "Apple · Default" },
  { id: "glass", name: "Liquid glass", line: "See-through frosted tiles, like iOS 26's Clear icons.", tag: "iOS 26 · Clear" },
  { id: "tinted", name: "Tinted", line: "Every tile in your theme's colour, like iOS 26's Tinted icons.", tag: "iOS 26 · Tinted" },
  { id: "mono", name: "Graphite", line: "Dark tiles; the open page turns white. Like iOS 26's Dark icons.", tag: "iOS 26 · Dark" },
  { id: "line", name: "Outline → solid", line: "Like iOS tab bars: the open page's icon turns solid.", tag: "SF Symbols" },
  { id: "bold", name: "Bold", line: "Thick, confident glyphs that read well from far away." },
  { id: "light", name: "Light", line: "Thin and elegant, for a calm, minimal sidebar." },
  { id: "duotone", name: "Soft duotone", line: "Two tones with a light fill. Calm and premium." },
  { id: "gradient", name: "Gradient", line: "Each glyph in its own two colours, glowing when open." },
  { id: "classic", name: "Classic", line: "The thin grey outlines from before." },
];

const FONT_OPTIONS: { id: FontChoice; name: string; family: string; line: string }[] = [
  { id: "inter", name: "Inter Display", family: '"Inter Variable", system-ui, sans-serif', line: "The closest to Apple's San Francisco. Clean and neutral." },
  { id: "geist", name: "Geist", family: '"Geist Variable", system-ui, sans-serif', line: "Sharp and technical, like Vercel and modern dev tools." },
  { id: "jakarta", name: "Plus Jakarta Sans", family: '"Plus Jakarta Sans Variable", system-ui, sans-serif', line: "Rounder and warmer. Friendly, like creator apps." },
];

/** A spring as a CSS easing curve (the same maths as SwiftUI's spring(duration:bounce:)). */
function springEasing(damping: number, response: number) {
  const w = (2 * Math.PI) / response;
  const wd = w * Math.sqrt(1 - damping * damping);
  const f = (t: number) => 1 - Math.exp(-damping * w * t) * (Math.cos(wd * t) + ((damping * w) / wd) * Math.sin(wd * t));
  const points = Array.from({ length: 41 }, (_, i) => (i === 40 ? 1 : +f((1.1 * i) / 40).toFixed(3)));
  return `linear(${points.join(", ")})`;
}

const MOTION_OPTIONS: { id: Motion; name: string; line: string; easing: string; ms: number }[] = [
  { id: "smooth", name: "Smooth", line: "Glides and settles, no bounce. Apple's default.", easing: "cubic-bezier(0.32, 0.72, 0, 1)", ms: 620 },
  { id: "lively", name: "Lively", line: "A small, physical spring. Like iPhone sheets.", easing: springEasing(0.74, 0.5), ms: 900 },
  { id: "snappy", name: "Snappy", line: "Fast and tight, for people who click a lot.", easing: "cubic-bezier(0.2, 0.9, 0.1, 1)", ms: 300 },
];

/* ------------------------------------------------------------------ the page */

export default function AppearancePage() {
  const [a, update] = useAppearance();
  const isDefault = JSON.stringify(a) === JSON.stringify(DEFAULT_APPEARANCE);
  const custom = a.custom;
  const customLook: Look = {
    id: "custom", name: "Your own", line: "Pick any two colours. The whole app follows them.",
    bg: "#f6f6f9", glows: [hexA(custom.main, 0.55), hexA(custom.glow, 0.5), hexA(custom.glow, 0.35)],
    ink: [mix(custom.main), "#0b0b18"], brand: [custom.main, custom.main, custom.glow],
  };

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <PageHeader
        title="Customize theme"
        description="Make CLIPFORGE feel like yours: a look for the mood you're in, your own picture, the icons, the font and how things move. It changes as you click, and stays on this computer."
        action={<Button variant="secondary" icon={<RotateCcw className="size-4" />} disabled={isDefault} onClick={() => update(null)}>Back to default</Button>}
      />

      <Section title="Design" description="A whole new design for the app: the layout, the menu, the cards, the buttons and the colours all change.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {DESIGNS.map((d) => (
            <Option key={d.id} active={a.visual === d.id} onPick={() => update({ visual: d.id })} title={d.name} line={d.line}>
              <DesignSwatch id={d.id} />
            </Option>
          ))}
        </div>
      </Section>

      <Section title="Look" description="The colours and the light behind every page. Each one works in light and dark mode.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {STYLES.map((look) => (
            <LookCard key={look.id} look={look} active={a.visual === look.id} onPick={() => update({ visual: look.id })}
              badge={look.id === "spatial" ? "visionOS" : look.id === "clipforge" ? "Default" : undefined} />
          ))}
        </div>
      </Section>

      <Section title="Mood" description="Looks made for how you feel today.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {MOODS.map((look) => (
            <LookCard key={look.id} look={look} active={a.visual === look.id} onPick={() => update({ visual: look.id })} badge={look.mood} />
          ))}
        </div>
      </Section>

      <Section title="Your own look" description="Choose a main colour and a glow colour.">
        <div className="grid gap-4 lg:grid-cols-3">
          <LookCard look={customLook} active={a.visual === "custom"} onPick={() => update({ visual: "custom" })} badge="Custom" />
          <Card className={clsx("p-5 lg:col-span-2", a.visual !== "custom" && "opacity-70")}>
            <div className="grid gap-5 sm:grid-cols-2">
              <ColourField label="Main colour" hint="Buttons, links, the open page" value={custom.main}
                onChange={(main) => update({ visual: "custom", custom: { ...custom, main } })} />
              <ColourField label="Glow colour" hint="The light behind the pages" value={custom.glow}
                onChange={(glow) => update({ visual: "custom", custom: { ...custom, glow } })} />
            </div>
            <label className="mt-5 block">
              <span className="flex items-center justify-between text-[13px] font-medium text-text">
                Glow strength <span className="tabular-nums text-muted">{custom.strength}%</span>
              </span>
              <input type="range" min={0} max={100} value={custom.strength} className="mt-2 w-full accent-[var(--primary)]"
                onChange={(e) => update({ visual: "custom", custom: { ...custom, strength: Number(e.target.value) } })} />
            </label>
            <p className="mt-4 text-[12px] font-medium uppercase tracking-[0.06em] text-faint">Quick picks</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {PRESETS.map((p) => (
                <button key={p.name} type="button" onClick={() => update({ visual: "custom", custom: { ...custom, main: p.main, glow: p.glow } })}
                  className="press flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-[13px] font-medium text-text transition-colors hover:border-primary/40">
                  <span className="size-4 rounded-full" style={{ background: `linear-gradient(135deg, ${p.main}, ${p.glow})` }} aria-hidden />
                  {p.name}
                </button>
              ))}
            </div>
          </Card>
        </div>
      </Section>

      <Section title="Your picture" description="Put your own photo behind every page: your channel art, a place you love, anything. Add a few and switch between them.">
        <WallpaperSection appearance={a} update={update} />
      </Section>

      <Section title="Icons" description="How the pages in the sidebar are drawn. Colour tiles are the Apple default; the next three are iOS 26's icon looks.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {ICONS.map((o) => (
            <Option key={o.id} active={a.icons === o.id} onPick={() => update({ icons: o.id })} title={o.name} line={o.line} tag={o.tag}>
              <IconPreview style={o.id} />
            </Option>
          ))}
        </div>
      </Section>

      <Section title="Font" description="The typeface for the whole app. All three are free and look the same on Windows, Mac and phones.">
        <div className="grid gap-4 sm:grid-cols-3">
          {FONT_OPTIONS.map((o) => (
            <Option key={o.id} active={a.font === o.id} onPick={() => update({ font: o.id })} title={o.name} line={o.line}>
              <div className="rounded-xl bg-surface-2/70 px-4 py-3.5" style={{ fontFamily: o.family }}>
                <p className="text-[26px] font-bold leading-tight tracking-[-0.03em] text-text">Good evening.</p>
                <p className="mt-1 text-[22px] font-semibold tabular-nums tracking-[-0.02em] text-text">12,480 <span className="text-[13px] text-success">+18%</span></p>
                <p className="mt-1 text-[13px] text-muted">Aa Bb Gg Rr 0123456789</p>
              </div>
            </Option>
          ))}
        </div>
      </Section>

      <Section title="Motion" description="How things move: pages, sheets, buttons and switches. Hover a card to try it.">
        <div className="grid gap-4 sm:grid-cols-3">
          {MOTION_OPTIONS.map((o) => (
            <Option key={o.id} active={a.motion === o.id} onPick={() => update({ motion: o.id })} title={o.name} line={o.line}>
              <MotionDemo easing={o.easing} ms={o.ms} />
            </Option>
          ))}
        </div>
      </Section>

      <p className="mt-10 flex items-center justify-center gap-2 text-center text-[12px] text-faint">
        <Palette className="size-3.5" aria-hidden />
        Your theme is saved in this browser. With "Reduce motion" on in Windows or macOS, the backgrounds stay still.
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ pieces */

function Section({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <section className="mt-10 first-of-type:mt-0">
      <h2 className="text-lg font-semibold tracking-tight text-text">{title}</h2>
      <p className="mb-4 mt-0.5 text-[13.5px] text-muted">{description}</p>
      {children}
    </section>
  );
}

function Tick({ on }: { on: boolean }) {
  return (
    <span aria-hidden className={clsx("grid size-[22px] shrink-0 place-items-center rounded-full border transition-all duration-300 ease-[var(--ease-spring)]",
      on ? "scale-105 border-primary bg-primary text-white" : "border-border text-transparent")}>
      <Check className="size-3.5" strokeWidth={3} />
    </span>
  );
}

function Option({ active, onPick, title, line, tag, children }: {
  active: boolean; onPick: () => void; title: string; line: string; tag?: string; children: ReactNode;
}) {
  return (
    <button type="button" aria-pressed={active} onClick={onPick}
      className={clsx("group glass-card flex flex-col rounded-2xl border p-4 text-left transition-[transform,box-shadow,border-color] duration-500 ease-[var(--ease-apple)] hover:-translate-y-0.5",
        active ? "border-transparent shadow-[0_0_0_2px_var(--primary),var(--shadow)]" : "hover:border-primary/30")}>
      <div className="mb-3 w-full">{children}</div>
      <span className="flex w-full items-center gap-2">
        <span className="text-[15px] font-semibold text-text">{title}</span>
        <span className="ml-auto"><Tick on={active} /></span>
      </span>
      <span className="mt-1 text-[13px] leading-snug text-muted">{line}</span>
      {tag && <span className="mt-2 rounded-md bg-primary-soft px-1.5 py-0.5 text-[11px] font-semibold text-primary">{tag}</span>}
    </button>
  );
}

function LookCard({ look, active, onPick, badge }: { look: Look; active: boolean; onPick: () => void; badge?: string }) {
  return (
    <Option active={active} onPick={onPick} title={look.name} line={look.line}>
      <Swatch look={look} badge={badge} />
    </Option>
  );
}

/** A small picture of the app in a look: the sidebar, the light behind the page, a card and a button. */
function Swatch({ look, badge }: { look: Look; badge?: string }) {
  const [g1, g2, g3] = look.glows;
  const glass = look.id === "spatial";
  // 0.7.20: each look is a whole design; the small picture shows its sidebar and card shapes too.
  const lightSide = look.id === "rise" || look.id === "sunshine";
  const side = look.id === "rise" ? "linear-gradient(180deg,#fffaf1,#fdf1e3)" : look.id === "sunshine" ? "linear-gradient(180deg,#fff6c9,#ffe9a3)"
    : look.id === "aurora" ? `linear-gradient(165deg, ${look.brand[0]}, ${look.brand[1]} 55%, ${look.brand[2]})`
      : `linear-gradient(180deg, ${look.ink[0]}, ${look.ink[1]})`;
  const card = {
    spatial: "rounded-2xl border border-white/70 bg-white/45 backdrop-blur-md shadow-lg",
    aurora: "rounded-xl border border-violet-400/70 bg-white/85 shadow-[0_6px_16px_-8px_rgba(124,58,237,.6)]",
    rise: "rounded-xl bg-white shadow-[0_6px_16px_-8px_rgba(120,70,30,.35)]",
    ignite: "rounded-none border-2 border-black bg-white shadow-[3px_3px_0_#000]",
    sunshine: "rounded-2xl border-2 border-pink-300/60 bg-white/90",
  }[look.id as string] ?? "rounded-lg border border-black/5 bg-white/85";
  return (
    <div className="relative h-36 overflow-hidden rounded-xl border border-border" style={{ background: look.bg }}>
      <div aria-hidden className="absolute -inset-[20%] transition-transform duration-[1600ms] ease-[var(--ease-apple)] group-hover:translate-x-[4%] group-hover:rotate-3 group-hover:scale-110"
        style={{ background: `radial-gradient(60% 60% at 20% 15%, ${g1}, transparent 70%), radial-gradient(55% 55% at 90% 25%, ${g2}, transparent 70%), radial-gradient(70% 55% at 55% 105%, ${g3}, transparent 70%)` }} />
      <div aria-hidden className={clsx("absolute left-0 flex w-[24%] flex-col gap-1.5 p-2", glass ? "inset-y-2 left-2 rounded-2xl" : "inset-y-0",
        look.id === "ignite" && "border-r-[3px]")}
        style={{ background: side, borderColor: look.brand[0] }}>
        <span className="mb-1 size-3 rounded-[4px]" style={{ background: `linear-gradient(135deg, ${look.brand[0]}, ${look.brand[2]})` }} />
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i} className={clsx("h-1.5", look.id === "ignite" ? "rounded-none" : "rounded-full")} style={{ background: i === 1 ? (lightSide ? look.brand[0] : look.id === "aurora" ? "rgba(255,255,255,.85)" : look.brand[1]) : lightSide ? "rgba(0,0,0,.14)" : "rgba(255,255,255,.18)", width: i === 1 ? "90%" : `${70 - i * 6}%` }} />
        ))}
      </div>
      <div aria-hidden className="absolute bottom-3 left-[30%] right-3 top-3 flex flex-col gap-2">
        <span className="h-2.5 w-1/2 rounded-full bg-black/60" />
        <span className={clsx("flex-1 p-2", card)}>
          <span className="block h-1.5 w-3/4 rounded-full bg-black/15" />
          <span className="mt-1.5 block h-1.5 w-1/2 rounded-full bg-black/10" />
        </span>
        <span className={clsx("h-5 w-16 self-end shadow-sm", look.id === "ignite" ? "rounded-none shadow-[2px_2px_0_#000]" : glass || look.id === "sunshine" ? "rounded-full" : "rounded-md")} style={{ background: `linear-gradient(135deg, ${look.brand[0]}, ${look.brand[1]} 52%, ${look.brand[2]})` }} />
      </div>
      {badge && (
        <span className="absolute right-2 top-2 rounded-full bg-black/55 px-2 py-0.5 text-[10.5px] font-semibold text-white backdrop-blur">{badge}</span>
      )}
    </div>
  );
}

const PREVIEW_ICONS: [string, LucideIcon][] = [["/", Brain], ["/videos", Clapperboard], ["/schedule", CalendarClock], ["/learning", GraduationCap]];

/** Four sidebar icons in one style, on the sidebar's dark colour; the first is the open page. */
function IconPreview({ style }: { style: IconStyle }) {
  return (
    <div className="ink ink-glow flex items-center justify-around rounded-xl px-3 py-4" style={{ zoom: 1.4 }}>
      {PREVIEW_ICONS.map(([href, Icon], i) => <NavIcon key={href} href={href} icon={Icon} look={style} on={i === 0} />)}
    </div>
  );
}

/** A ball that travels with one motion style: it plays on hover, and again on each click. */
function MotionDemo({ easing, ms }: { easing: string; ms: number }) {
  const track = useRef<HTMLDivElement>(null);
  const ball = useRef<HTMLSpanElement>(null);
  const play = () => {
    const el = ball.current;
    const box = track.current;
    if (!el || !box || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const far = `translateX(${box.clientWidth - el.offsetWidth - 24}px)`;
    el.getAnimations().forEach((x) => x.cancel());
    el.animate([{ transform: "translateX(0)" }, { transform: far }], { duration: ms, easing, fill: "forwards" })
      .finished.then(() => el.animate([{ transform: far }, { transform: "translateX(0)" }], { duration: ms, easing, delay: 300, fill: "forwards" }))
      .catch(() => undefined);
  };
  return (
    <div ref={track} onPointerEnter={play} className="relative h-16 overflow-hidden rounded-xl bg-surface-2/70">
      <span className="absolute inset-x-3 top-1/2 h-px bg-border" aria-hidden />
      <span ref={ball} className="absolute left-3 top-1/2 -mt-4 block size-8 rounded-full bg-brand shadow-glow" aria-hidden />
    </div>
  );
}

function ColourField({ label, hint, value, onChange }: { label: string; hint: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="flex items-center gap-3">
      <span className="relative size-12 shrink-0 overflow-hidden rounded-2xl border border-border shadow-sm" style={{ background: value }}>
        <input type="color" value={value} onChange={(e) => onChange(e.target.value)} className="absolute inset-0 size-full cursor-pointer opacity-0" aria-label={label} />
      </span>
      <span className="min-w-0">
        <span className="block text-[14px] font-semibold text-text">{label}</span>
        <span className="block text-[12.5px] text-muted">{hint}</span>
        <span className="block font-mono text-[12px] uppercase text-faint">{value}</span>
      </span>
    </label>
  );
}

function hexA(hex: string, alpha: number) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

/** The sidebar's top colour in "Your own": the main colour, mostly dark. */
function mix(hex: string) {
  const n = parseInt(hex.slice(1), 16);
  const c = (v: number) => Math.round(v * 0.24 + 0x12 * 0.76);
  return `rgb(${c((n >> 16) & 255)}, ${c((n >> 8) & 255)}, ${c(n & 255)})`;
}

