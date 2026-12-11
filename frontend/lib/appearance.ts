// The person's "Customize theme" choices (the page at /appearance). Kept in this browser only, like the
// light/dark choice, and applied as attributes on <html> that app/theme-visuals.css reads.
import { useCallback, useSyncExternalStore } from "react";

import { APPEARANCE_KEY as KEY, FONTS, ICON_STYLES, MOTIONS, PICTURE, VISUALS, WALLPAPERS_KEY } from "./appearance-script";

export { FONTS, ICON_STYLES, MOTIONS, VISUALS };

export type Visual = (typeof VISUALS)[number];
export type IconStyle = (typeof ICON_STYLES)[number];
export type FontChoice = (typeof FONTS)[number];
export type Motion = (typeof MOTIONS)[number];
export type CustomColours = { main: string; glow: string; strength: number };
/** "Your picture": which saved picture is the background, how blurred (px) and how faded (%) it is. */
export type PhotoSettings = { id: string | null; blur: number; dim: number };
export type Appearance = {
  visual: Visual; icons: IconStyle; font: FontChoice; motion: Motion; custom: CustomColours; photo: PhotoSettings;
};
/** A background picture the person added: a downsized JPEG, and a colour picked from it for buttons and links. */
export type Wallpaper = { id: string; src: string; accent: string };

export const DEFAULT_APPEARANCE: Appearance = {
  visual: "clipforge",
  icons: "tiles",
  font: "inter",
  motion: "smooth",
  custom: { main: "#0a84ff", glow: "#ff6b9d", strength: 60 },
  photo: { id: null, blur: 6, dim: 45 },
};

const EVENT = "cf-appearance";
/** Sent when a choice could not be saved in this browser (it still applies until the page is closed). */
export const UNSAVED_EVENT = "cf-appearance-unsaved";
const HEX = /^#[0-9a-f]{6}$/i;

const clamp = (v: unknown, lo: number, hi: number, fallback: number) => {
  const n = Number(v);
  return Number.isFinite(n) ? Math.min(hi, Math.max(lo, Math.round(n))) : fallback;
};

const pick = <T extends string>(list: readonly T[], v: unknown, fallback: T): T =>
  list.includes(v as T) ? (v as T) : fallback;

function parse(raw: string | null): Appearance {
  const d = DEFAULT_APPEARANCE;
  if (!raw) return d;
  try {
    const v = JSON.parse(raw) as Partial<Appearance>;
    const c = (v.custom ?? {}) as Partial<CustomColours>;
    const p = (v.photo ?? {}) as Partial<PhotoSettings>;
    return {
      visual: pick(VISUALS, v.visual, d.visual),
      icons: pick(ICON_STYLES, v.icons, d.icons),
      font: pick(FONTS, v.font, d.font),
      motion: pick(MOTIONS, v.motion, d.motion),
      custom: {
        main: typeof c.main === "string" && HEX.test(c.main) ? c.main : d.custom.main,
        glow: typeof c.glow === "string" && HEX.test(c.glow) ? c.glow : d.custom.glow,
        strength: clamp(c.strength, 0, 100, d.custom.strength),
      },
      photo: {
        id: typeof p.id === "string" ? p.id : null,
        blur: clamp(p.blur, 0, 40, d.photo.blur),
        dim: clamp(p.dim, 0, 90, d.photo.dim),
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
  const wall = a.visual === "photo" ? wallpapers().find((w) => w.id === a.photo.id) : undefined;
  if (wall) {
    root.style.setProperty("--cf-wall", `url("${wall.src}")`);
    root.style.setProperty("--cf-wall-accent", wall.accent);
  } else {
    root.style.removeProperty("--cf-wall");
  }
  root.style.setProperty("--cf-wall-blur", `${a.photo.blur}px`);
  root.style.setProperty("--cf-wall-dim", String(a.photo.dim));
  if (a.visual === "clipforge" || (a.visual === "photo" && !wall)) delete root.dataset.visual;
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
    if (e.key === WALLPAPERS_KEY) wallCache = undefined;
    if (e.key === KEY || e.key === WALLPAPERS_KEY) {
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
      // Storage full (background pictures) or switched off: still apply for this visit, and say so, because
      // the choice will be gone on the next start (the Customize theme page shows the message).
      window.dispatchEvent(new Event(UNSAVED_EVENT));
    }
    applyAppearance(next);
    window.dispatchEvent(new Event(EVENT));
  }, []);
  return [value, update] as const;
}

/* ------------------------------------------------------------------ the person's own pictures */

const MAX_WALLPAPERS = 6;
/** Characters the saved pictures may take together (about 3 MB of the browser's ~5 MB for this site). */
const WALLPAPER_BUDGET = 3_000_000;
const EMPTY: Wallpaper[] = [];
let wallCache: Wallpaper[] | undefined;

/** The saved pictures (read once, then kept in memory: they can be a few megabytes). */
function wallpapers(): Wallpaper[] {
  if (wallCache) return wallCache;
  try {
    const list = JSON.parse(localStorage.getItem(WALLPAPERS_KEY) || "[]") as Wallpaper[];
    wallCache = Array.isArray(list)
      ? list.filter((w) => w && typeof w.id === "string" && typeof w.src === "string" && PICTURE.test(w.src) && HEX.test(w.accent))
      : EMPTY;
  } catch {
    wallCache = EMPTY;
  }
  return wallCache;
}

function saveWallpapers(list: Wallpaper[]) {
  localStorage.setItem(WALLPAPERS_KEY, JSON.stringify(list)); // throws when the browser's storage is full
  wallCache = list;
  window.dispatchEvent(new Event(EVENT));
}

/** Loads a picture, shrinks it to at most 1920 px on its long side, and picks a lively colour from it. */
async function toWallpaper(file: File): Promise<Wallpaper> {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, 1920 / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("This browser can't read pictures.");
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const src = canvas.toDataURL("image/jpeg", 0.8);
    // The accent: the average of the picture's most colourful pixels, made bright enough for buttons.
    const small = document.createElement("canvas");
    small.width = small.height = 40;
    const sctx = small.getContext("2d");
    let accent = "#5b47e0";
    if (sctx) {
      sctx.drawImage(img, 0, 0, 40, 40);
      const px = sctx.getImageData(0, 0, 40, 40).data;
      let r = 0, g = 0, b = 0, total = 0;
      for (let i = 0; i < px.length; i += 4) {
        const max = Math.max(px[i], px[i + 1], px[i + 2]);
        const min = Math.min(px[i], px[i + 1], px[i + 2]);
        const weight = (max - min) ** 2 + 1;
        r += px[i] * weight; g += px[i + 1] * weight; b += px[i + 2] * weight; total += weight;
      }
      accent = vivid(r / total, g / total, b / total);
    }
    return { id: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`, src, accent };
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** The same hue, with enough colour and a middle lightness, so white text on it stays readable. */
function vivid(r: number, g: number, b: number) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  let h = 0;
  const d = max - min;
  if (d) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60;
  }
  const s = d ? Math.max(0.55, Math.min(0.85, d / (1 - Math.abs(max + min - 1)))) : 0.5;
  const l = 0.47;
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
  const [r1, g1, b1] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  const hex = (v: number) => Math.round((v + m) * 255).toString(16).padStart(2, "0");
  return `#${hex(r1)}${hex(g1)}${hex(b1)}`;
}

/** The person's saved background pictures, with add and remove. */
export function useWallpapers() {
  const list = useSyncExternalStore(subscribe, wallpapers, () => EMPTY);
  const add = useCallback(async (file: File) => {
    if (!file.type.startsWith("image/")) throw new Error("That file isn't a picture.");
    if (file.size > 25 * 1024 * 1024) throw new Error("That picture is too large (25 MB at most).");
    const wall = await toWallpaper(file);
    const next = [wall, ...wallpapers()].slice(0, MAX_WALLPAPERS);
    // Browsers give a site about 5 MB of storage, shared with the theme and profile choices: keep the pictures
    // well under it, so later choices can still be saved.
    if (JSON.stringify(next).length > WALLPAPER_BUDGET) {
      throw new Error("Your pictures already use the room this browser gives CLIPFORGE. Remove one, then add this one.");
    }
    try {
      saveWallpapers(next);
    } catch {
      throw new Error("There's no room left to save more pictures in this browser. Remove one and try again.");
    }
    return wall;
  }, []);
  const remove = useCallback((id: string) => {
    try {
      saveWallpapers(wallpapers().filter((w) => w.id !== id));
    } catch {
      /* storage may be unavailable */
    }
  }, []);
  return { list, add, remove, max: MAX_WALLPAPERS };
}
