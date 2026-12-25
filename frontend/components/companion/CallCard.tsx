"use client";

import clsx from "clsx";
import { MessageSquareText, Mic, MicOff, Minimize2, PhoneOff } from "lucide-react";
import { useEffect, useState } from "react";
import { Character, type Mood, type Who } from "./Character";

/** 0.8.5: a call with the assistant: it listens and answers until you hang up or say bye. The app stays usable next to it. */
export function CallCard({ who, name, mood, status, since, muted, small, you, it, level, onMute, onEnd, onSmall, onChat }: {
  who: Who; name: string; mood: Mood; status: string; since: number | null; muted: boolean; small: boolean; you: string; it: string; level: React.RefObject<number>;
  onMute: () => void; onEnd: () => void; onSmall: () => void; onChat: () => void;
}) {
  if (small) {
    return (
      <div className="cf-comp fixed bottom-5 right-5 z-[60] flex items-center gap-1 rounded-full border border-border bg-surface py-1 pl-1 pr-2 text-text shadow-pop">
        <button type="button" onClick={onSmall} aria-label={`Open the call with ${name}`} className="flex items-center gap-2 rounded-full pr-2"><Character who={who} mood={mood} size={52} level={level} />
          <span className="text-left text-[13px] leading-tight"><b className="font-semibold">{name}</b><span className="block text-[12px] text-muted"><Clock since={since} /></span></span></button>
        <Round label={muted ? "Unmute" : "Mute"} on={muted} onClick={onMute} small>{muted ? <MicOff /> : <Mic />}</Round>
        <Round label="Hang up" danger onClick={onEnd} small><PhoneOff /></Round>
      </div>
    );
  }
  return (
    <section role="dialog" aria-label={`Call with ${name}`} data-who={who}
      className="cf-comp cf-call fixed inset-x-3 bottom-3 z-[60] flex flex-col items-center overflow-hidden rounded-[28px] px-6 pb-6 pt-4 text-white shadow-pop sm:inset-x-auto sm:bottom-6 sm:right-6 sm:w-[340px]">
      <header className="flex w-full items-center justify-between text-[13px] text-white/70">
        <Clock since={since} />
        <button type="button" onClick={onSmall} aria-label="Make the call small" title="Make it small" className="grid size-9 place-items-center rounded-full hover:bg-white/10"><Minimize2 className="size-4" /></button>
      </header>
      <div className="relative my-2 grid size-[200px] place-items-center">
        <span aria-hidden className={clsx("cf-call-ring", (mood === "listening" || mood === "talking") && "cf-call-on")} /><span aria-hidden className={clsx("cf-call-ring cf-call-ring2", (mood === "listening" || mood === "talking") && "cf-call-on")} />
        <Character who={who} mood={mood} size={176} level={level} />
      </div>
      <p className="text-[21px] font-semibold leading-tight">{name}</p>
      <p role="status" className="mt-0.5 min-h-5 text-center text-[13px] text-white/75">{status}</p>
      <div className="mt-3 flex h-[104px] w-full flex-col justify-end gap-1.5 overflow-hidden text-center text-[14px] leading-snug" aria-live="polite">
        {you && <p className="line-clamp-2 text-white/60">{you}</p>}
        {it && <p className="line-clamp-4 font-medium">{it}</p>}
        {!you && !it && <p className="text-white/60">Just talk. Say “bye” or “band karo” to hang up.</p>}
      </div>
      <div className="mt-4 flex items-center gap-5">
        <Round label={muted ? "Unmute" : "Mute"} on={muted} onClick={onMute}>{muted ? <MicOff /> : <Mic />}</Round>
        <Round label="Hang up" danger onClick={onEnd}><PhoneOff /></Round>
        <Round label="Write instead" onClick={onChat}><MessageSquareText /></Round>
      </div>
    </section>
  );
}

function Clock({ since }: { since: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const s = since ? Math.max(0, Math.floor((now - since) / 1000)) : 0;
  return <span className="tabular-nums">{since ? `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : "Calling…"}</span>;
}

function Round({ label, on, danger, small, onClick, children }: { label: string; on?: boolean; danger?: boolean; small?: boolean; onClick: () => void; children: React.ReactElement }) {
  return <button type="button" onClick={onClick} aria-label={label} title={label} aria-pressed={on}
    className={clsx("grid shrink-0 place-items-center rounded-full transition-colors [&>svg]:size-5", small ? "size-9 [&>svg]:size-4" : danger ? "size-16 [&>svg]:size-6" : "size-12",
      danger ? "bg-red-600 text-white hover:bg-red-500" : small ? "bg-surface-2 text-text hover:bg-border" : on ? "bg-white text-black" : "bg-white/15 text-white hover:bg-white/25")}>{children}</button>;
}
