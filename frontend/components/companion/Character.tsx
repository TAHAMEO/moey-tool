"use client";

import { useEffect, useId, useRef } from "react";

export type Who = "chiku" | "mishti";
export type Mood = "idle" | "listening" | "thinking" | "talking" | "working" | "happy" | "worried" | "sleepy";

/** The colours of the two characters. Chiku is a round golden fruit with a leaf; Mishti a pink sweet with a flower. */
const LOOK = {
  chiku: { light: "#ffe2a8", mid: "#ffb34d", deep: "#e07b1f", rim: "#a94e0c", belly: "#fff3d6", cheek: "#ff7a59", iris: "#5b2c0f", limb: "#f09a35", top: "#58c26b", topDeep: "#2c8a45" },
  mishti: { light: "#ffe0ee", mid: "#ff9cc6", deep: "#e65a97", rim: "#a82f68", belly: "#fff3f8", cheek: "#ff5d8f", iris: "#4b1d4f", limb: "#fb84b6", top: "#fff6d8", topDeep: "#ffcf4a" },
} as const;

const SQUINT = "M-9 3 Q0 -9 9 3"; // happy, closed eyes

/**
 * Drawn in code, so it is sharp at any size and needs no picture. Its eyes follow the pointer; `level` (0..1, a ref so
 * nothing re-renders) opens the mouth with the voice.
 */
export function Character({ who, mood = "idle", size = 120, level, still = false }: {
  who: Who; mood?: Mood; size?: number; level?: React.RefObject<number>; still?: boolean;
}) {
  const id = who[0] + useId().replace(/[^\w-]/g, "");
  const c = LOOK[who];
  const root = useRef<SVGSVGElement>(null);
  const eyes = useRef<SVGGElement>(null);
  const mouth = useRef<SVGPathElement>(null);

  useEffect(() => {
    if (still) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
    function look(e: PointerEvent) {
      const box = root.current?.getBoundingClientRect();
      if (!box || !eyes.current || calm.matches) return;
      const dx = e.clientX - (box.left + box.width / 2), dy = e.clientY - (box.top + box.height / 2);
      const far = Math.hypot(dx, dy) || 1, reach = Math.min(1, far / 220);
      eyes.current.style.transform = `translate(${((dx / far) * 5 * reach).toFixed(1)}px, ${((dy / far) * 4 * reach).toFixed(1)}px)`;
    }
    window.addEventListener("pointermove", look, { passive: true });
    return () => window.removeEventListener("pointermove", look);
  }, [still]);

  useEffect(() => {
    if (mood !== "talking") return;
    let frame = 0;
    const started = performance.now();
    const draw = (now: number) => {
      const t = (now - started) / 1000;
      const made = 0.35 + 0.35 * Math.sin(t * 17) * Math.sin(t * 5.3) + 0.2 * Math.sin(t * 29);
      const open = Math.max(0.06, Math.min(1, level?.current != null && level.current >= 0 ? level.current : made));
      const h = 4 + open * 17, w = 12 - open * 2.5;
      mouth.current?.setAttribute("d", `M${100 - w} 121 Q100 ${117 - open * 2} ${100 + w} 121 Q${100 + w - 1} ${121 + h} 100 ${121 + h} Q${100 - w + 1} ${121 + h} ${100 - w} 121 Z`);
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [mood, level]);

  const smiling = mood === "happy", shut = mood === "sleepy";
  const eye = (x: number) => (
    <g key={x} transform={`translate(${x} 96)`}>
      {smiling || shut ? (
        <path d={smiling ? SQUINT : "M-9 -2 Q0 7 9 -2"} fill="none" stroke={c.iris} strokeWidth="4.5" strokeLinecap="round" />
      ) : (
        <g className={still ? undefined : "cf-ch-blink"}>
          <ellipse rx="15" ry="17.5" fill="#fff" />
          <ellipse rx="15" ry="17.5" fill="none" stroke={c.rim} strokeOpacity=".28" strokeWidth="1.4" />
          <g>
            <ellipse cy="1.5" rx="10.8" ry="13" fill={c.iris} />
            <ellipse cy="6.5" rx="7.5" ry="6" fill={`url(#${id}i)`} />
            <circle cx="-3.6" cy="-4.4" r="4.3" fill="#fff" />
            <circle cx="4.4" cy="5" r="2" fill="#fff" opacity=".85" />
          </g>
          {who === "mishti" && <path d={x < 100 ? "M-13 -9 l-6 -4 M-15 -3.5 l-7 -1" : "M13 -9 l6 -4 M15 -3.5 l7 -1"} stroke={c.iris} strokeWidth="2.8" strokeLinecap="round" />}
        </g>
      )}
    </g>
  );
  const brow = mood === "worried" ? ["M64 74 q10 -9 20 -6", "M136 74 q-10 -9 -20 -6"] : mood === "thinking" ? ["M66 70 q9 -5 18 -1", "M134 64 q-9 -7 -18 -2"] : null;

  return (
    <svg ref={root} width={size} height={size} viewBox="0 0 200 200" data-mood={mood} className={still ? "cf-ch" : "cf-ch cf-ch-live"} role="img" aria-label={who === "chiku" ? "Chiku" : "Mishti"}>
      <defs>
        <radialGradient id={`${id}b`} cx=".36" cy=".26" r=".86"><stop offset="0" stopColor={c.light} /><stop offset=".46" stopColor={c.mid} /><stop offset="1" stopColor={c.deep} /></radialGradient>
        <radialGradient id={`${id}f`} cx=".5" cy=".4" r=".6"><stop offset="0" stopColor={c.belly} /><stop offset=".7" stopColor={c.belly} stopOpacity=".75" /><stop offset="1" stopColor={c.belly} stopOpacity="0" /></radialGradient>
        <radialGradient id={`${id}c`}><stop offset="0" stopColor={c.cheek} stopOpacity=".72" /><stop offset="1" stopColor={c.cheek} stopOpacity="0" /></radialGradient>
        <linearGradient id={`${id}i`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset="1" stopColor={c.mid} stopOpacity=".95" /></linearGradient>
        <linearGradient id={`${id}l`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={c.top} /><stop offset="1" stopColor={c.topDeep} /></linearGradient>
      </defs>
      <ellipse className="cf-ch-shadow" cx="100" cy="184" rx="46" ry="7" fill="#000" opacity=".22" />
      <g className="cf-ch-body">
        {/* feet */}
        <ellipse cx="80" cy="174" rx="15" ry="9.5" fill={c.deep} /><ellipse cx="120" cy="174" rx="15" ry="9.5" fill={c.deep} />
        <ellipse cx="78" cy="171" rx="9" ry="4" fill={c.light} opacity=".45" /><ellipse cx="118" cy="171" rx="9" ry="4" fill={c.light} opacity=".45" />
        {/* arms */}
        <g className="cf-ch-arm-l"><path d="M40 122 q-19 7 -17 23" fill="none" stroke={c.limb} strokeWidth="13" strokeLinecap="round" /></g>
        <g className="cf-ch-arm-r"><path d="M160 122 q19 7 17 23" fill="none" stroke={c.limb} strokeWidth="13" strokeLinecap="round" /></g>
        {/* what grows on top */}
        <g className="cf-ch-top">
          {who === "chiku" ? (<>
            <path d="M100 44 q-2 -13 4 -21" fill="none" stroke="#7a4a1c" strokeWidth="6" strokeLinecap="round" />
            <path d="M103 27 C108 4 137 0 151 10 C145 31 121 39 103 27 Z" fill={`url(#${id}l)`} />
            <path d="M106 26 q20 -13 39 -14" fill="none" stroke="#fff" strokeOpacity=".5" strokeWidth="2.4" strokeLinecap="round" />
            <path d="M101 30 C92 13 72 12 64 20 C70 35 87 39 101 30 Z" fill={`url(#${id}l)`} opacity=".92" />
          </>) : null}
        </g>
        {/* body */}
        <path d={who === "chiku" ? "M100 36 C146 36 170 70 170 108 C170 150 140 176 100 176 C60 176 30 150 30 108 C30 70 54 36 100 36 Z"
          : "M100 38 C142 36 172 66 170 106 C169 128 176 176 100 176 C24 176 31 128 30 106 C28 66 58 36 100 38 Z"} fill={`url(#${id}b)`} />
        <ellipse cx="100" cy="122" rx="52" ry="45" fill={`url(#${id}f)`} />
        <path d="M52 78 C58 58 74 49 90 47" fill="none" stroke="#fff" strokeOpacity=".62" strokeWidth="8" strokeLinecap="round" />
        <circle cx="47" cy="93" r="4" fill="#fff" opacity=".5" />
        {who === "chiku" ? <g fill={c.rim} opacity=".2"><circle cx="146" cy="78" r="2.2" /><circle cx="154" cy="92" r="1.7" /><circle cx="142" cy="66" r="1.5" /></g>
          : <g strokeWidth="3.4" strokeLinecap="round" opacity=".8"><path d="M144 70 l5 4" stroke="#fff" /><path d="M155 90 l1 6" stroke="#ffe27a" /><path d="M66 60 l5 -4" stroke="#ffe27a" /></g>}
        {who === "mishti" && <g className="cf-ch-top">
            <g transform="translate(138 48)">
              {[0, 72, 144, 216, 288].map((a) => <ellipse key={a} cy="-12" rx="8.6" ry="12.5" transform={`rotate(${a})`} fill={c.top} stroke={c.deep} strokeOpacity=".3" strokeWidth="1.2" />)}
              <circle r="7.5" fill={c.topDeep} /><circle cx="-2" cy="-2" r="2.3" fill="#fff" opacity=".7" />
            </g>
        </g>}
        {/* face */}
        <ellipse cx="54" cy="119" rx="15" ry="10" fill={`url(#${id}c)`} /><ellipse cx="146" cy="119" rx="15" ry="10" fill={`url(#${id}c)`} />
        <g ref={eyes} className="cf-ch-eyes">{eye(73)}{eye(127)}</g>
        {brow?.map((d) => <path key={d} d={d} fill="none" stroke={c.iris} strokeWidth="4" strokeLinecap="round" />)}
        {mood === "talking" ? <path ref={mouth} d="M88 121 Q100 118 112 121 Q111 130 100 130 Q89 130 88 121 Z" fill="#7d1f2d" stroke={c.iris} strokeWidth="2.6" strokeLinejoin="round" />
          : smiling ? (<><path d="M84 118 Q100 122 116 118 Q114 140 100 140 Q86 140 84 118 Z" fill="#7d1f2d" stroke={c.iris} strokeWidth="2.6" strokeLinejoin="round" /><ellipse cx="100" cy="134.5" rx="8" ry="4" fill="#ff8f9c" /></>)
          : mood === "worried" ? <path d="M90 128 Q100 119 110 128" fill="none" stroke={c.iris} strokeWidth="4" strokeLinecap="round" />
          : mood === "thinking" ? <path d="M94 124 q7 -3 13 1" fill="none" stroke={c.iris} strokeWidth="4" strokeLinecap="round" />
          : mood === "sleepy" ? <ellipse cx="100" cy="125" rx="5" ry="4" fill="#7d1f2d" />
          : <path d="M87 119 Q93.5 128 100 120.5 Q106.5 128 113 119" fill="none" stroke={c.iris} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />}
        {/* at work: headphones */}
        {mood === "working" && (<g>
          <path d="M31 100 C28 42 62 24 100 24 C138 24 172 42 169 100" fill="none" stroke="#20242f" strokeWidth="8" strokeLinecap="round" />
          <path d="M40 74 C48 44 72 31 98 30" fill="none" stroke="#fff" strokeOpacity=".28" strokeWidth="2.6" strokeLinecap="round" />
          <rect x="19" y="84" width="22" height="38" rx="11" fill="#2d3342" /><rect x="159" y="84" width="22" height="38" rx="11" fill="#2d3342" />
          <rect x="24" y="92" width="6" height="22" rx="3" fill={c.mid} /><rect x="170" y="92" width="6" height="22" rx="3" fill={c.mid} />
        </g>)}
      </g>
      {mood === "thinking" && <g className="cf-ch-dots" fill="#fff" stroke={c.rim} strokeOpacity=".3" strokeWidth="1"><circle cx="164" cy="54" r="4.5" /><circle cx="176" cy="40" r="6.5" /><circle cx="184" cy="20" r="9" /></g>}
      {mood === "listening" && <g className="cf-ch-waves" fill="none" stroke={c.mid} strokeWidth="4.5" strokeLinecap="round"><path d="M182 88 q9 14 0 28" /><path d="M191 80 q14 22 0 44" /><path d="M18 88 q-9 14 0 28" /><path d="M9 80 q-14 22 0 44" /></g>}
      {mood === "happy" && <g className="cf-ch-sparks" fill={c.topDeep === "#ffcf4a" ? "#ffcf4a" : "#ffd84d"}>{[[22, 46], [178, 50], [30, 16], [168, 14]].map(([x, y], i) => <path key={i} transform={`translate(${x} ${y}) scale(${i > 1 ? 0.7 : 1})`} d="M0 -10 Q1.6 -1.6 10 0 Q1.6 1.6 0 10 Q-1.6 1.6 -10 0 Q-1.6 -1.6 0 -10 Z" />)}</g>}
      {mood === "sleepy" && <g className="cf-ch-zzz" fill="#8fa3ff" fontFamily="inherit" fontWeight="800"><text x="156" y="52" fontSize="20">z</text><text x="170" y="34" fontSize="26">Z</text></g>}
    </svg>
  );
}
