// The "Customize theme" choices that app/layout.tsx applies before the first paint. No React here, so the
// root layout (a server component) can import it; lib/appearance.ts has the rest.
export const APPEARANCE_KEY = "cf-appearance";

export const VISUALS = ["clipforge", "spatial", "aurora", "rise", "ignite", "sunshine", "custom"] as const;
export const ICON_STYLES = ["tiles", "duotone", "line", "classic"] as const;
export const FONTS = ["inter", "geist", "jakarta"] as const;
export const MOTIONS = ["smooth", "lively", "snappy"] as const;

/** Runs in <head> before the first paint, so a saved look never flashes the default one. */
export const appearanceScript = `try{var a=JSON.parse(localStorage.getItem("${APPEARANCE_KEY}")||"null");if(a){var r=document.documentElement,o=function(l,v){return l.indexOf(v)>=0?v:null},h=/^#[0-9a-f]{6}$/i,v=o(${JSON.stringify(VISUALS)},a.visual);if(v&&v!=="clipforge")r.dataset.visual=v;var i=o(${JSON.stringify(ICON_STYLES)},a.icons);if(i)r.dataset.icons=i;var f=o(${JSON.stringify(FONTS)},a.font);if(f)r.dataset.font=f;var m=o(${JSON.stringify(MOTIONS)},a.motion);if(m)r.dataset.motion=m;var c=a.custom||{};if(h.test(c.main))r.style.setProperty("--cv-main",c.main);if(h.test(c.glow))r.style.setProperty("--cv-glow",c.glow);var s=Number(c.strength);if(s>=0&&s<=100)r.style.setProperty("--cv-s",String(Math.round(s)))}}catch(e){}`;
