"use client";

import clsx from "clsx";
import { useRef, useState } from "react";
import type { Template } from "@/lib/types";

/** A real Short made with the template (rendered by CLIPFORGE from a public-domain interview): a still that plays while
 * the pointer or the keyboard is on it. Two-speaker templates and
 * your own are drawn as a simple sketch of their layout. */
export function TemplatePicture({ template: t }: { template: Template }) {
  const video = useRef<HTMLVideoElement>(null);
  const [on, setOn] = useState(false);
  if (!t.builtin || t.layout === "split") return <Sketch template={t} />;
  const start = () => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    setOn(true);
    void video.current?.play().catch(() => undefined);
  };
  const stop = () => { setOn(false); video.current?.pause(); };
  return (
    <span className="relative block aspect-[9/16] bg-slate-900" onPointerEnter={start} onPointerLeave={stop} onFocus={start} onBlur={stop}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`/template-previews/${t.key}.webp`} alt={t.description ?? ""} loading="lazy" className="absolute inset-0 size-full object-cover" />
      <video ref={video} src={on ? `/template-previews/${t.key}.mp4` : undefined} muted loop playsInline autoPlay={on} preload="none" aria-hidden
        className={`absolute inset-0 size-full object-cover transition-opacity duration-300 ${on ? "opacity-100" : "opacity-0"}`} />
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
