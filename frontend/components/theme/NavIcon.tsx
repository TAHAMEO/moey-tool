import type { LucideIcon } from "lucide-react";
import type { CSSProperties } from "react";
import { GLYPHS, type GlyphName } from "./glyphs";

// Each sidebar page: its glyph and its tile colour (light at the top, deeper at the bottom, like iPhone Settings).
const PAGES: Record<string, [GlyphName, string]> = {
  "/": ["brain", "linear-gradient(160deg, #b46cff, #7c3aed)"],
  "/dashboard": ["chart", "linear-gradient(160deg, #4fc3ff, #2563eb)"],
  "/today": ["today", "linear-gradient(160deg, #3ee0c4, #0d9488)"],
  "/videos": ["videos", "linear-gradient(160deg, #ff7ab8, #db2777)"],
  "/schedule": ["schedule", "linear-gradient(160deg, #ffa25c, #ea580c)"],
  "/autopilot": ["auto", "linear-gradient(160deg, #ff8a4c, #dc2626)"],
  "/connections": ["bot", "linear-gradient(160deg, #8f98ff, #4f46e5)"],
  "/skills": ["skills", "linear-gradient(160deg, #ee8dff, #9333ea)"],
  "/learning": ["learn", "linear-gradient(160deg, #5ee08f, #16a34a)"],
  "/appearance": ["theme", "conic-gradient(from 210deg, #ff5f6d, #ffc371, #47e891, #3fa9ff, #a66bff, #ff5f6d)"],
  "/settings": ["settings", "linear-gradient(160deg, #aeaeb2, #636366)"],
  "/about": ["about", "linear-gradient(160deg, #6cc8ff, #0284c7)"],
};

/** A sidebar icon in all four styles; the "Customize theme" choice (data-icons on <html>) shows one of them. */
export function NavIcon({ href, icon: Icon }: { href: string; icon: LucideIcon }) {
  const page = PAGES[href];
  if (!page) return <Icon className="size-[18px] text-faint" aria-hidden />;
  const g = GLYPHS[page[0]] as { line: string; fill: string; tint: string; duo?: string };
  return (
    <span className="cf-ni" style={{ "--tile": page[1] } as CSSProperties} aria-hidden>
      <svg className="cf-ni-fill" viewBox="0 0 256 256" fill="currentColor"><path d={g.fill} /></svg>
      <svg className="cf-ni-line" viewBox="0 0 256 256" fill="currentColor"><path d={g.line} /></svg>
      <svg className="cf-ni-duo" viewBox="0 0 256 256" fill="currentColor"><path d={g.tint} opacity={0.2} /><path d={g.duo ?? g.line} /></svg>
      <Icon className="cf-ni-classic" />
    </span>
  );
}
