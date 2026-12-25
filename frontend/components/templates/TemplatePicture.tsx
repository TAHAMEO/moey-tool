"use client";

import clsx from "clsx";
import type { Template } from "@/lib/types";
import { CaptionLook } from "./CaptionLook";

const LAYOUTS: Record<string, string> = { split: "Two people", headline: "Headline on top", stack: "Second video below", fit: "Whole frame" };

/** The template's captions as they really look; your own templates are drawn as a simple sketch of their layout. */
export function TemplatePicture({ template: t }: { template: Template }) {
  if (!t.builtin) return <Sketch template={t} />;
  return (
    <span className="relative block">
      <CaptionLook name={`template-${t.key}`} alt={`${t.name}: ${t.description ?? ""}`} />
      {LAYOUTS[t.layout] && <span className="absolute bottom-2 left-2 rounded-md bg-black/55 px-1.5 py-0.5 text-[11px] font-medium text-white">{LAYOUTS[t.layout]}</span>}
    </span>
  );
}

function Sketch({ template: t }: { template: Template }) {
  const s = t.style;
  const page = t.background && t.background !== "blur" ? t.background : "#1E293B";
  const panel = t.layout === "headline";
  return (
    <span className="relative block aspect-[9/16] overflow-hidden" style={{ background: panel ? page : "#334155" }}>
      {panel && (
        <>
          <span className="absolute inset-x-3 top-[11%] text-center text-[13px] font-bold leading-snug">
            <span style={{ color: t.title_color, background: t.title === "plain" ? undefined : t.title_box }} className="box-decoration-clone px-1.5 py-0.5">Your headline here</span>
          </span>
          <span className="absolute inset-x-0 top-[23.5%] h-[49%] bg-slate-500" />
        </>
      )}
      {t.layout === "stack" && <><Person className="inset-x-0 top-0 h-1/2" /><span className="absolute inset-x-0 top-1/2 h-1/2 border-t-2 border-white/60 bg-slate-600" /></>}
      {t.layout === "split" && (
        <>
          <Person className="inset-x-0 top-0 h-1/2 bg-[#31475E]" />
          <Person className="inset-x-0 top-1/2 h-1/2 border-t-2 border-white/60 bg-[#5B4A3C]" />
        </>
      )}
      {panel ? <Person className="inset-x-0 top-[23.5%] h-[49%]" /> : t.layout !== "stack" && t.layout !== "split" && <Person className="inset-x-0 bottom-0 top-[18%]" />}
      <span className={clsx("absolute inset-x-2 text-center text-[15px] font-extrabold", t.layout === "split" || t.layout === "stack" ? "top-[46.5%]" : "top-[74%]")} style={{ color: s.text_color ?? "#FFFFFF", textShadow: "0 1px 3px #000" }}>
        your <span style={{ color: s.highlight_color ?? "#FFE500" }}>words</span> <span style={{ color: s.keyword_color ?? s.highlight_color ?? "#FFE500" }}>here</span>
      </span>
    </span>
  );
}

function Person({ className }: { className: string }) {
  return (
    <span className={clsx("absolute overflow-hidden", className)} aria-hidden>
      <svg viewBox="0 0 100 90" preserveAspectRatio="xMidYMax slice" className="absolute inset-x-0 bottom-0 size-full fill-white/25">
        <circle cx="50" cy="38" r="15" /><path d="M18 90c0-20 14-32 32-32s32 12 32 32z" />
      </svg>
    </span>
  );
}
