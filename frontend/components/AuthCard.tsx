"use client";

import { CalendarClock, Captions, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { BrandMark } from "@/components/brand";

const POINTS = [
  { icon: Sparkles, text: "Finds the strongest moments in a long video" },
  { icon: Captions, text: "Edits vertical clips with captions" },
  { icon: CalendarClock, text: "Posts them on your schedule" },
];

/** The sign-in and first-run pages: the form on the right, CLIPFORGE in brief on the left (large screens). */
export function AuthCard({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <section className="ink ink-glow relative hidden flex-col justify-between overflow-hidden p-12 lg:flex">
        <div className="flex items-center gap-3">
          <BrandMark className="size-10" />
          <span className="text-base font-semibold tracking-[0.06em]">CLIPFORGE</span>
        </div>
        <div className="max-w-md">
          <h2 className="text-[34px] font-semibold leading-[1.15] tracking-[-0.02em]">
            Turn long videos into <span className="text-gradient">Shorts</span> people watch.
          </h2>
          <ul className="mt-8 space-y-3.5">
            {POINTS.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3 text-[15px] text-muted">
                <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-white/[0.07] text-primary ring-1 ring-inset ring-white/10">
                  <Icon className="size-4" aria-hidden />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-[12px] text-faint">Made by Abdul Ahad and Taha Amin</p>
      </section>
      <div className="flex items-center justify-center px-4 py-10">
        <div className="w-full max-w-[400px] animate-fade-up">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <BrandMark />
            <span className="text-[15px] font-semibold tracking-[0.06em]">CLIPFORGE AI</span>
          </div>
          <h1 className="text-[28px] font-semibold tracking-[-0.02em]">{title}</h1>
          <p className="mt-1.5 text-[15px] text-muted">{subtitle}</p>
          <div className="mt-7 rounded-2xl border border-border bg-surface/90 p-6 shadow-pop backdrop-blur">{children}</div>
        </div>
      </div>
    </main>
  );
}
