"use client";

import { useEffect, useId, useRef } from "react";

export type Who = "chiku" | "mishti" | "bolt" | "momo" | "sheru" | "bhootu" | "chai" | "panda" | "mirchi" | "dino";
export type Mood = "idle" | "listening" | "thinking" | "talking" | "working" | "happy" | "worried" | "sleepy";

type Look = { light: string; mid: string; deep: string; rim: string; belly: string; cheek: string; iris: string; limb: string; top: string; topDeep: string };
/** The colours of the characters (0.8.5: ten of them). */
const LOOK: Record<Who, Look> = {
  chiku: { light: "#ffe2a8", mid: "#ffb34d", deep: "#e07b1f", rim: "#a94e0c", belly: "#fff3d6", cheek: "#ff7a59", iris: "#5b2c0f", limb: "#f09a35", top: "#58c26b", topDeep: "#2c8a45" },
  mishti: { light: "#ffe0ee", mid: "#ff9cc6", deep: "#e65a97", rim: "#a82f68", belly: "#fff3f8", cheek: "#ff5d8f", iris: "#4b1d4f", limb: "#fb84b6", top: "#fff6d8", topDeep: "#ffcf4a" },
  bolt: { light: "#eaf2ff", mid: "#9db7e8", deep: "#5673b8", rim: "#2f4580", belly: "#eaf2ff", cheek: "#ff6fae", iris: "#5ff2ff", limb: "#7f99cf", top: "#ffd84d", topDeep: "#f59e0b" },
  momo: { light: "#f7f0ff", mid: "#c9b3f0", deep: "#8d72c9", rim: "#5c4396", belly: "#ffffff", cheek: "#ff8fb6", iris: "#2d5b3a", limb: "#b59ce4", top: "#ffb3cd", topDeep: "#8d72c9" },
  sheru: { light: "#ffeab0", mid: "#fbc64b", deep: "#dd9420", rim: "#8a4b10", belly: "#fff5d9", cheek: "#ff8a5c", iris: "#5a2d0c", limb: "#f2b437", top: "#c8601c", topDeep: "#8f3d0c" },
  bhootu: { light: "#ffffff", mid: "#e6e9ff", deep: "#a9b0ee", rim: "#6a70c4", belly: "#ffffff", cheek: "#ff9ec4", iris: "#2a2d63", limb: "#d8dcff", top: "#a9b0ee", topDeep: "#6a70c4" },
  chai: { light: "#f3c48e", mid: "#cf8745", deep: "#9a5522", rim: "#5d2f0e", belly: "#e9b27a", cheek: "#ff7d5a", iris: "#3f1c08", limb: "#c57e40", top: "#ffffff", topDeep: "#e4d3c2" },
  panda: { light: "#ffffff", mid: "#f4f4f6", deep: "#c3c5d0", rim: "#4b4d5a", belly: "#ffffff", cheek: "#ff9db5", iris: "#1d1e26", limb: "#2b2d38", top: "#2b2d38", topDeep: "#15161d" },
  mirchi: { light: "#ff9d7d", mid: "#f03e34", deep: "#b3151d", rim: "#6d0711", belly: "#ff8069", cheek: "#ffb067", iris: "#3a0509", limb: "#d92a2a", top: "#5fcf5a", topDeep: "#23803a" },
  dino: { light: "#d3f7b8", mid: "#7fd66a", deep: "#3a9c4a", rim: "#1d6431", belly: "#f3ffd9", cheek: "#ffa27a", iris: "#173d22", limb: "#69c25a", top: "#ffb347", topDeep: "#ee7a2b" },
};
const ROUND = "M100 36 C146 36 170 70 170 108 C170 150 140 176 100 176 C60 176 30 150 30 108 C30 70 54 36 100 36 Z";
const BODY: Partial<Record<Who, string>> = {
  mishti: "M100 38 C142 36 172 66 170 106 C169 128 176 176 100 176 C24 176 31 128 30 106 C28 66 58 36 100 38 Z",
  bolt: "M62 42 H138 Q170 42 170 74 V144 Q170 176 138 176 H62 Q30 176 30 144 V74 Q30 42 62 42 Z",
  momo: "M100 44 C146 42 172 72 170 110 C168 152 140 176 100 176 C60 176 32 152 30 110 C28 72 54 42 100 44 Z",
  bhootu: "M100 32 C144 32 168 66 168 108 V168 Q160 182 148 172 Q136 160 124 172 Q112 184 100 172 Q88 160 76 172 Q64 184 52 172 Q40 160 32 170 V108 C32 66 56 32 100 32 Z",
  chai: "M36 50 Q36 44 44 44 H156 Q164 44 164 50 L152 160 Q150 176 134 176 H66 Q50 176 48 160 Z",
  mirchi: "M100 40 C146 34 174 64 168 104 C163 142 136 168 100 176 C80 181 62 190 48 182 C60 178 66 172 66 166 C44 154 30 130 30 104 C30 66 58 42 100 40 Z",
};
/** What stands behind the body: ears, mane, tail. */
function Behind({ who, c }: { who: Who; c: Look }) {
  if (who === "momo") return (<>
    <g className="cf-ch-tail"><path d="M158 158 C190 156 194 122 178 108" fill="none" stroke={c.deep} strokeWidth="13" strokeLinecap="round" /></g>
    <path d="M42 84 L42 26 Q43 18 50 23 L92 50 Z" fill={c.mid} /><path d="M158 84 L158 26 Q157 18 150 23 L108 50 Z" fill={c.mid} />
    <path d="M51 66 L51 38 L74 53 Z" fill={c.top} /><path d="M149 66 L149 38 L126 53 Z" fill={c.top} />
  </>);
  if (who === "sheru") return (<>
    <g className="cf-ch-tail"><path d="M156 160 C186 162 192 138 184 122" fill="none" stroke={c.deep} strokeWidth="8" strokeLinecap="round" /><circle cx="184" cy="118" r="10" fill={c.top} /></g>
    <g fill={c.topDeep}>{Array.from({ length: 14 }, (_, i) => <ellipse key={i} cx="100" cy="24" rx="17" ry="22" transform={`rotate(${i * (360 / 14)} 100 100)`} />)}</g>
    <g fill={c.top}>{Array.from({ length: 14 }, (_, i) => <ellipse key={i} cx="100" cy="31" rx="15" ry="20" transform={`rotate(${(i + 0.5) * (360 / 14)} 100 102)`} />)}</g>
  </>);
  if (who === "panda") return <g fill={c.top}><circle cx="50" cy="52" r="21" /><circle cx="150" cy="52" r="21" /><circle cx="50" cy="52" r="10" fill="#565968" /><circle cx="150" cy="52" r="10" fill="#565968" /></g>;
  if (who === "dino") return (<>
    <g className="cf-ch-tail"><path d="M150 168 C186 172 196 150 194 132 C184 148 170 148 156 142 Z" fill={c.deep} /></g>
    <g fill={c.top} stroke={c.topDeep} strokeWidth="2" strokeLinejoin="round"><path d="M84 42 L100 10 L116 42 Z" /><path d="M122 46 L146 22 L148 58 Z" /><path d="M78 46 L54 22 L52 58 Z" /><path d="M150 70 L177 60 L168 92 Z" /></g>
  </>);
  if (who === "bolt") return (<>
    <rect x="17" y="88" width="18" height="36" rx="8" fill={c.deep} /><rect x="165" y="88" width="18" height="36" rx="8" fill={c.deep} />
  </>);
  return null;
}
/** What is drawn on the body, under the face. */
function Marks({ who, c }: { who: Who; c: Look }) {
  switch (who) {
    case "chiku": return <g fill={c.rim} opacity=".2"><circle cx="146" cy="78" r="2.2" /><circle cx="154" cy="92" r="1.7" /><circle cx="142" cy="66" r="1.5" /></g>;
    case "mishti": return <g strokeWidth="3.4" strokeLinecap="round" opacity=".8"><path d="M144 70 l5 4" stroke="#fff" /><path d="M155 90 l1 6" stroke="#ffe27a" /><path d="M66 60 l5 -4" stroke="#ffe27a" /></g>;
    case "bolt": return (<>
      <rect x="42" y="64" width="116" height="80" rx="27" fill="#141c35" /><path d="M58 72 Q76 66 104 67" fill="none" stroke="#fff" strokeOpacity=".22" strokeWidth="5" strokeLinecap="round" />
      <g fill={c.rim} opacity=".4"><circle cx="46" cy="58" r="3" /><circle cx="154" cy="58" r="3" /></g>
      <rect x="82" y="154" width="36" height="8" rx="4" fill={c.rim} opacity=".35" /><circle className="cf-ch-lamp" cx="90" cy="158" r="2.6" fill="#63f5a5" /><circle cx="100" cy="158" r="2.6" fill={c.top} /><circle cx="110" cy="158" r="2.6" fill="#ff6f6f" />
    </>);
    case "momo": return (<>
      <g fill="none" stroke={c.deep} strokeWidth="5" strokeLinecap="round" opacity=".7"><path d="M100 50 v13" /><path d="M86 52 l3 11" /><path d="M114 52 l-3 11" /></g>
      <g stroke={c.rim} strokeOpacity=".6" strokeWidth="2.4" strokeLinecap="round"><path d="M46 112 L22 106" /><path d="M46 120 L21 122" /><path d="M154 112 L178 106" /><path d="M154 120 L179 122" /></g>
    </>);
    case "sheru": return <g fill={c.rim} opacity=".35"><circle cx="62" cy="128" r="1.9" /><circle cx="70" cy="133" r="1.9" /><circle cx="138" cy="128" r="1.9" /><circle cx="130" cy="133" r="1.9" /></g>;
    case "panda": return <g fill={c.top}><ellipse cx="71" cy="98" rx="22" ry="26" transform="rotate(18 71 98)" /><ellipse cx="129" cy="98" rx="22" ry="26" transform="rotate(-18 129 98)" /></g>;
    case "chai": return (<>
      <path d="M36 50 Q36 44 44 44 H156 Q164 44 164 50 L162 66 H38 Z" fill="#fff" opacity=".78" /><ellipse cx="100" cy="66" rx="61" ry="5" fill="#ffe3bd" opacity=".9" />
      <g stroke="#fff" strokeOpacity=".28" strokeWidth="4" strokeLinecap="round"><path d="M62 146 L66 170" /><path d="M81 150 L83 172" /><path d="M100 151 V173" /><path d="M119 150 L117 172" /><path d="M138 146 L134 170" /></g>
      <path d="M48 76 L55 140" stroke="#fff" strokeOpacity=".5" strokeWidth="6" strokeLinecap="round" />
    </>);
    case "mirchi": return <path d="M146 64 C156 78 158 96 153 112" fill="none" stroke="#fff" strokeOpacity=".28" strokeWidth="6" strokeLinecap="round" />;
    case "dino": return <g stroke={c.deep} strokeOpacity=".32" strokeWidth="4" strokeLinecap="round" fill="none"><path d="M78 148 Q100 155 122 148" /><path d="M82 160 Q100 166 118 160" /></g>;
    default: return null;
  }
}
/** A small nose, where the character has one. */
function Nose({ who, c }: { who: Who; c: Look }) {
  if (who === "momo") return <path d="M95.5 108.5 h9 l-4.5 5.5 z" fill="#ff7ba6" stroke="#ff7ba6" strokeWidth="2" strokeLinejoin="round" />;
  if (who === "sheru") return <path d="M92 106 h16 l-8 9 z" fill={c.rim} stroke={c.rim} strokeWidth="3" strokeLinejoin="round" />;
  if (who === "panda") return <ellipse cx="100" cy="111" rx="6.5" ry="4.6" fill={c.top} />;
  if (who === "dino") return <g fill={c.rim} opacity=".55"><circle cx="94" cy="109" r="2" /><circle cx="106" cy="109" r="2" /></g>;
  return null;
}

const SQUINT = "M-9 3 Q0 -9 9 3"; // happy, closed eyes

/**
 * Drawn in code, so it is sharp at any size and needs no picture. Its eyes follow the pointer; `level` (0..1, a ref so
 * nothing re-renders) opens the mouth with the voice.
 */
export function Character({ who, mood = "idle", size = 120, level, still = false }: {
  who: Who; mood?: Mood; size?: number; level?: React.RefObject<number>; still?: boolean;
}) {
  const id = who + useId().replace(/[^\w-]/g, "");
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
        <path d={smiling ? SQUINT : "M-9 -2 Q0 7 9 -2"} fill="none" stroke={who === "panda" ? "#fff" : c.iris} strokeWidth="4.5" strokeLinecap="round" />
      ) : who === "bolt" ? (
        <g className={still ? undefined : "cf-ch-blink"}><rect x="-10" y="-15" width="20" height="30" rx="10" fill={c.iris} opacity=".25" transform="scale(1.35 1.2)" /><rect x="-10" y="-15" width="20" height="30" rx="10" fill={c.iris} /><circle cx="-3" cy="-6" r="3.6" fill="#fff" /></g>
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
          {(who === "mishti" || who === "mirchi" || who === "chai" || who === "momo") && <path d={x < 100 ? "M-13 -9 l-6 -4 M-15 -3.5 l-7 -1" : "M13 -9 l6 -4 M15 -3.5 l7 -1"} stroke={c.iris} strokeWidth="2.8" strokeLinecap="round" />}
        </g>
      )}
    </g>
  );
  const brow = mood === "worried" ? ["M64 74 q10 -9 20 -6", "M136 74 q-10 -9 -20 -6"] : mood === "thinking" ? ["M66 70 q9 -5 18 -1", "M134 64 q-9 -7 -18 -2"] : null;

  return (
    <svg ref={root} width={size} height={size} viewBox="0 0 200 200" data-mood={mood} data-who={who} className={still ? "cf-ch" : "cf-ch cf-ch-live"} role="img" aria-label="Your assistant">
      <defs>
        <radialGradient id={`${id}b`} cx=".36" cy=".26" r=".86"><stop offset="0" stopColor={c.light} /><stop offset=".46" stopColor={c.mid} /><stop offset="1" stopColor={c.deep} /></radialGradient>
        <radialGradient id={`${id}f`} cx=".5" cy=".4" r=".6"><stop offset="0" stopColor={c.belly} /><stop offset=".7" stopColor={c.belly} stopOpacity=".75" /><stop offset="1" stopColor={c.belly} stopOpacity="0" /></radialGradient>
        <radialGradient id={`${id}c`}><stop offset="0" stopColor={c.cheek} stopOpacity=".72" /><stop offset="1" stopColor={c.cheek} stopOpacity="0" /></radialGradient>
        <linearGradient id={`${id}i`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset="1" stopColor={c.mid} stopOpacity=".95" /></linearGradient>
        <linearGradient id={`${id}l`} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor={c.top} /><stop offset="1" stopColor={c.topDeep} /></linearGradient>
      </defs>
      <ellipse className="cf-ch-shadow" cx="100" cy="184" rx="46" ry="7" fill="#000" opacity=".22" />
      <g className="cf-ch-body">
        <Behind who={who} c={c} />
        {/* feet */}
        {who !== "bhootu" && <>
        <ellipse cx="80" cy="174" rx="15" ry="9.5" fill={c.deep} /><ellipse cx="120" cy="174" rx="15" ry="9.5" fill={c.deep} />
        <ellipse cx="78" cy="171" rx="9" ry="4" fill={c.light} opacity=".45" /><ellipse cx="118" cy="171" rx="9" ry="4" fill={c.light} opacity=".45" />
        </>}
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
          </>) : who === "bolt" ? (<>
            <path d="M100 44 V24" stroke={c.deep} strokeWidth="6" strokeLinecap="round" /><circle className="cf-ch-lamp" cx="100" cy="17" r="10" fill={`url(#${id}l)`} /><circle cx="97" cy="13" r="3" fill="#fff" opacity=".8" />
          </>) : who === "chai" ? (
            <g className="cf-ch-steam" fill="none" stroke="#fff" strokeWidth="6" strokeLinecap="round" opacity=".85"><path d="M78 36 q-9 -10 0 -19 q8 -9 1 -16" /><path d="M101 34 q-9 -11 0 -20 q8 -8 1 -15" /><path d="M124 36 q-9 -10 0 -19 q8 -9 1 -16" /></g>
          ) : null}
        </g>
        {/* body */}
        <path d={BODY[who] ?? ROUND} fill={`url(#${id}b)`} />
        {who !== "bolt" && <ellipse cx="100" cy="122" rx="52" ry="45" fill={`url(#${id}f)`} opacity={who === "chai" || who === "mirchi" ? 0.55 : 1} />}
        <path d="M52 78 C58 58 74 49 90 47" fill="none" stroke="#fff" strokeOpacity=".62" strokeWidth="8" strokeLinecap="round" />
        <circle cx="47" cy="93" r="4" fill="#fff" opacity=".5" />
        <Marks who={who} c={c} />
        {who === "mirchi" && <g className="cf-ch-top">
          <path d="M100 32 C98 18 106 8 120 8" fill="none" stroke={c.topDeep} strokeWidth="9" strokeLinecap="round" />
          <path d="M52 56 C58 34 82 28 100 28 C122 28 144 36 149 58 C140 50 132 52 126 62 C118 50 108 50 100 60 C92 50 82 50 75 62 C69 52 61 50 52 56 Z" fill={`url(#${id}l)`} />
        </g>}
        {who === "mishti" && <g className="cf-ch-top">
            <g transform="translate(138 48)">
              {[0, 72, 144, 216, 288].map((a) => <ellipse key={a} cy="-12" rx="8.6" ry="12.5" transform={`rotate(${a})`} fill={c.top} stroke={c.deep} strokeOpacity=".3" strokeWidth="1.2" />)}
              <circle r="7.5" fill={c.topDeep} /><circle cx="-2" cy="-2" r="2.3" fill="#fff" opacity=".7" />
            </g>
        </g>}
        {/* face */}
        <ellipse cx="54" cy="119" rx="15" ry="10" fill={`url(#${id}c)`} /><ellipse cx="146" cy="119" rx="15" ry="10" fill={`url(#${id}c)`} />
        <g ref={eyes} className="cf-ch-eyes">{eye(73)}{eye(127)}</g>
        <Nose who={who} c={c} />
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
      {mood === "happy" && <g className="cf-ch-sparks" fill="#ffd84d">{[[22, 46], [178, 50], [30, 16], [168, 14]].map(([x, y], i) => <path key={i} transform={`translate(${x} ${y}) scale(${i > 1 ? 0.7 : 1})`} d="M0 -10 Q1.6 -1.6 10 0 Q1.6 1.6 0 10 Q-1.6 1.6 -10 0 Q-1.6 -1.6 0 -10 Z" />)}</g>}
      {mood === "sleepy" && <g className="cf-ch-zzz" fill="#8fa3ff" fontFamily="inherit" fontWeight="800"><text x="156" y="52" fontSize="20">z</text><text x="170" y="34" fontSize="26">Z</text></g>}
    </svg>
  );
}
