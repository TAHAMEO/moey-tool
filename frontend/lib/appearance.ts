// The person's "Customize theme" choices (the page at /appearance). Kept in this browser only, like the
// light/dark choice, and applied as attributes on <html> that app/theme-visuals.css reads.
import { useCallback, useSyncExternalStore } from "react";

import { APPEARANCE_KEY as KEY, FONTS, ICON_STYLES, MOTIONS, VISUALS } from "./appearance-script";

export { FONTS, ICON_STYLES, MOTIONS, VISUALS };

export type Visual = (typeof VISUALS)[number];
export type IconStyle = (typeof ICON_STYLES)[number];
export type FontChoice = (typeof FONTS)[number];
export type Motion = (typeof MOTIONS)[number];
export type CustomColours = { main: string; glow: string; strength: number };
export type Appearance = { visual: Visual; icons: IconStyle; font: FontChoice; motion: Motion; custom: CustomColours };

export const DEFAULT_APPEARANCE: Appearance = {
  visual: "clipforge",
  icons: "tiles",
  font: "inter",
  motion: "smooth",
  custom: { main: "#0a84ff", glow: "#ff6b9d", strength: 60 },
};

const EVENT = "cf-appearance";
const HEX = /^#[0-9a-f]{6}$/i;

const pick = <T extends string>(list: readonly T[], v: unknown, fallback: T): T =>
  list.includes(v as T) ? (v as T) : fallback;

function parse(raw: string | null): Appearance {
  const d = DEFAULT_APPEARANCE;
  if (!raw) return d;
  try {
    const v = JSON.parse(raw) as Partial<Appearance>;
    const c = (v.custom ?? {}) as Partial<CustomColours>;
    const strength = Number(c.strength);
    return {
      visual: pick(VISUALS, v.visual, d.visual),
      icons: pick(ICON_STYLES, v.icons, d.icons),
      font: pick(FONTS, v.font, d.font),
      motion: pick(MOTIONS, v.motion, d.motion),
      custom: {
        main: typeof c.main === "string" && HEX.test(c.main) ? c.main : d.custom.main,
        glow: typeof c.glow === "string" && HEX.test(c.glow) ? c.glow : d.custom.glow,
        strength: Number.isFinite(strength) ? Math.min(100, Math.max(0, Math.round(strength))) : d.custom.strength,
      },
    };
  } catch {
    return d;
  }
}

function read(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** Puts the choices on <html>. The same steps run before the first paint (see appearanceScript). */
export function applyAppearance(a: Appearance) {
  const root = document.documentElement;
  if (a.visual === "clipforge") delete root.dataset.visual;
  else root.dataset.visual = a.visual;
  root.dataset.icons = a.icons;
  root.dataset.font = a.font;
  root.dataset.motion = a.motion;
  root.style.setProperty("--cv-main", a.custom.main);
  root.style.setProperty("--cv-glow", a.custom.glow);
  root.style.setProperty("--cv-s", String(a.custom.strength));
}

let cacheRaw: string | null | undefined;
let cacheValue: Appearance = DEFAULT_APPEARANCE;
function snapshot(): Appearance {
  const raw = read();
  if (raw !== cacheRaw) {
    cacheRaw = raw;
    cacheValue = parse(raw);
  }
  return cacheValue;
}

function subscribe(onChange: () => void) {
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) {
      applyAppearance(snapshot());
      onChange();
    }
  };
  window.addEventListener(EVENT, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(EVENT, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

/** The current choices, and a setter that saves and applies them at once. */
export function useAppearance() {
  const value = useSyncExternalStore(subscribe, snapshot, () => DEFAULT_APPEARANCE);
  const update = useCallback((change: Partial<Appearance> | null) => {
    const next = change === null ? DEFAULT_APPEARANCE : { ...snapshot(), ...change };
    try {
      if (change === null) localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      /* storage may be unavailable: still apply for this visit */
    }
    applyAppearance(next);
    window.dispatchEvent(new Event(EVENT));
  }, []);
  return [value, update] as const;
}
