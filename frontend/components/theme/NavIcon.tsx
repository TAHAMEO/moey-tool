import type { LucideIcon } from "lucide-react";
import { useId, type CSSProperties } from "react";
import type { IconStyle } from "@/lib/appearance-script";
import { GLYPHS, type Glyph, type GlyphName } from "./glyphs";

// Each sidebar page: its glyph and its two colours (light at the top, deeper at the bottom, like iPhone Settings).
const PAGES: Record<string, [GlyphName, string, string, string?]> = {
  "/": ["brain", "#b46cff", "#7c3aed"],
  "/dashboard": ["chart", "#4fc3ff", "#2563eb"],
  "/today": ["today", "#3ee0c4", "#0d9488"],
  "/videos": ["videos", "#ff7ab8", "#db2777"],
  "/doctor": ["heart", "#ff8fa3", "#e11d48"],
  "/editor": ["pen", "#5fd0ff", "#0369a1"],
  "/editing": ["skills", "#a78bfa", "#6d28d9"],
  "/templates": ["today", "#5eead4", "#0f766e"],
  "/pictures": ["image", "#ffd45e", "#d97706"],
  "/schedule": ["schedule", "#ffa25c", "#ea580c"],
  "/autopilot": ["auto", "#ff8a4c", "#dc2626"],
  "/connections": ["bot", "#8f98ff", "#4f46e5"],
  "/skills": ["skills", "#ee8dff", "#9333ea"],
  "/learning": ["learn", "#5ee08f", "#16a34a"],
  "/appearance": ["theme", "#ff8a5c", "#7c5cff", "conic-gradient(from 210deg, #ff5f6d, #ffc371, #47e891, #3fa9ff, #a66bff, #ff5f6d)"],
  "/settings": ["settings", "#c7c7cc", "#636366"],
  "/about": ["about", "#6cc8ff", "#0284c7"],
};

/**
 * A sidebar icon in every style; the "Customize theme" choice (data-icons on <html>) shows one of them.
 * `look` fixes the style instead (the previews on that page), and `on` draws it as the open page.
 */
export function NavIcon({ href, icon: Icon, look, on }: { href: string; icon: LucideIcon; look?: IconStyle; on?: boolean }) {
  const id = useId();
  const page = PAGES[href];
  if (!page) return <Icon className="size-[18px] text-faint" aria-hidden />;
  const [name, light, deep, tile] = page;
  const g: Glyph = GLYPHS[name];
  const vars = { "--tile": tile ?? `linear-gradient(160deg, ${light}, ${deep})`, "--tint": light, "--g1": light, "--g2": deep } as CSSProperties;
  const grad = `cf-g${id.replace(/[^a-zA-Z0-9]/g, "")}`;
  return (
    <span className="cf-ni" style={vars} data-style={look} data-on={on ? "" : undefined} aria-hidden>
      <svg className="cf-ni-fill" viewBox="0 0 256 256" fill="currentColor"><path d={g.fill} /></svg>
      <svg className="cf-ni-line" viewBox="0 0 256 256" fill="currentColor"><path d={g.line} /></svg>
      <svg className="cf-ni-bold" viewBox="0 0 256 256" fill="currentColor"><path d={g.bold} /></svg>
      <svg className="cf-ni-light" viewBox="0 0 256 256" fill="currentColor"><path d={g.light} /></svg>
      <svg className="cf-ni-duo" viewBox="0 0 256 256" fill="currentColor"><path d={g.tint} opacity={0.2} /><path d={g.duo ?? g.line} /></svg>
      <svg className="cf-ni-grad" viewBox="0 0 256 256">
        <defs>
          <linearGradient id={grad} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" style={{ stopColor: "var(--g1)" }} />
            <stop offset="1" style={{ stopColor: "var(--g2)" }} />
          </linearGradient>
        </defs>
        <path d={g.fill} fill={`url(#${grad})`} />
      </svg>
      <Icon className="cf-ni-classic" />
    </span>
  );
}
