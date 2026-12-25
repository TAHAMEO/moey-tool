"use client";

import clsx from "clsx";
import { useRef, useState } from "react";

/** 0.8.4: how a caption looks, drawn by CLIPFORGE's own caption renderer on a plain background (scripts/make_caption_previews.py).
 *  A still that moves while the pointer or the keyboard is on the card around it. */
export function CaptionLook({ name, alt, className, folder = "caption-previews" }: { name: string; alt: string; className?: string; folder?: string }) {
  const video = useRef<HTMLVideoElement>(null);
  const [on, setOn] = useState(false);
  const start = () => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    setOn(true);
    void video.current?.play().catch(() => undefined);
  };
  const stop = () => { setOn(false); video.current?.pause(); };
  return (
    <span className={clsx("relative block aspect-[4/3] w-full shrink-0 overflow-hidden bg-slate-900", className)} onPointerEnter={start} onPointerLeave={stop} onFocus={start} onBlur={stop}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`/${folder}/${name}.webp`} alt={alt} loading="lazy" className="absolute inset-0 size-full object-cover" />
      <video ref={video} src={on ? `/${folder}/${name}.mp4` : undefined} muted loop playsInline autoPlay={on} preload="none" aria-hidden
        className={clsx("absolute inset-0 size-full object-cover transition-opacity duration-200", on ? "opacity-100" : "opacity-0")} />
    </span>
  );
}
