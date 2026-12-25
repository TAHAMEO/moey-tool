"use client";

import clsx from "clsx";
import type { Template } from "@/lib/types";
import { CaptionLook } from "./CaptionLook";

/** The template on a drawn speaker, edited by CLIPFORGE itself (scripts/make_template_previews.py); your own ones are a simple sketch of their layout. */
export function TemplatePicture({ template: t }: { template: Template }) {
  if (!t.builtin) return <Sketch template={t} />;
  return <CaptionLook folder="template-previews" name={t.key!} alt={`${t.name}: ${t.description ?? ""}`} className="!aspect-[9/16]" />;
}

function Sketch({ template: t }: { template: Template }) {
  const s = t.style;
  const [one, two] = (t.background && t.background !== "blur" ? t.background : "#1E293B").split(",");
  const page = two ? `linear-gradient(170deg, ${one}, ${two})` : one;
  const panel = t.layout === "headline" || t.layout === "card";
  const over = t.layout === "title";
  const title = (
    <span className={clsx("absolute inset-x-3 top-[11%] text-[13px] font-bold leading-snug", t.title === "post" ? "text-left" : "text-center")}>
      {t.title === "question"
        ? <span className="mx-auto block w-[85%] overflow-hidden rounded-lg bg-white shadow"><span className="block h-3" style={{ background: t.title_box }} /><span className="block px-2 py-1.5" style={{ color: t.title_color }}>Your question here</span></span>
        : <span style={{ color: t.title_color, background: t.title === "plain" || t.title === "post" ? undefined : t.title_box }} className="box-decoration-clone px-1.5 py-0.5">Your headline here</span>}
    </span>
  );
  return (
    <span className="relative block aspect-[9/16] overflow-hidden" style={{ background: panel ? page : "#334155" }}>
      {panel && (
        <>
          {title}
          <span className={clsx("absolute h-[48%] bg-slate-500", t.layout === "card" ? "inset-x-[4.5%] top-[25%] rounded-xl" : "inset-x-0 top-[23.5%]")} />
        </>
      )}
      {t.layout === "stack" && <><Person className="inset-x-0 top-0 h-1/2" /><span className="absolute inset-x-0 top-1/2 h-1/2 border-t-2 border-white/60 bg-slate-600" /></>}
      {t.layout === "split" && (
        <>
          <Person className="inset-x-0 top-0 h-1/2 bg-[#31475E]" />
          <Person className="inset-x-0 top-1/2 h-1/2 border-t-2 border-white/60 bg-[#5B4A3C]" />
        </>
      )}
      {t.layout === "explain" && <><span className="absolute inset-x-0 top-0 grid h-[42%] place-items-center bg-indigo-700"><span className="size-10 rounded-full border-4 border-yellow-300" /></span><Person className="inset-x-0 bottom-0 h-[58%]" /></>}
      {panel ? <Person className={clsx("h-[48%]", t.layout === "card" ? "inset-x-[4.5%] top-[25%] rounded-xl" : "inset-x-0 top-[23.5%]")} /> : !["stack", "split", "explain"].includes(t.layout) && <Person className="inset-x-0 bottom-0 top-[18%]" />}
      {over && title}
      <span className={clsx("absolute inset-x-2 text-center text-[15px] font-extrabold", t.layout === "split" || t.layout === "stack" ? "top-[46.5%]" : t.layout === "explain" ? "top-[41%]" : "top-[74%]")} style={{ color: s.text_color ?? "#FFFFFF", textShadow: s.text_color === "#111111" ? undefined : "0 1px 3px #000" }}>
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
