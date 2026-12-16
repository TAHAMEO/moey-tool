// The "Customize theme" choices that app/layout.tsx applies before the first paint. No React here, so the
// root layout (a server component) can import it; lib/appearance.ts has the rest.
export const APPEARANCE_KEY = "cf-appearance";
/** The person's own background pictures, kept apart from the choices because they are large. */
export const WALLPAPERS_KEY = "cf-wallpapers";

export const VISUALS = ["clipforge", "spatial", "aurora", "rise", "ignite", "sunshine", "custom", "photo", "glass", "studio", "minimal", "macos", "fluent", "terminal"] as const;
// Tiles, glass, tinted and mono are iOS 26's Default, Clear, Tinted and Dark icon looks.
export const ICON_STYLES = ["tiles", "glass", "tinted", "mono", "line", "bold", "light", "duotone", "gradient", "classic"] as const;
export const FONTS = ["inter", "geist", "jakarta"] as const;
export const MOTIONS = ["smooth", "lively", "snappy"] as const;

export type IconStyle = (typeof ICON_STYLES)[number];

/** A picture as a data URL: only these are ever put into the page's styles. */
export const PICTURE = /^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/;

/** Runs in <head> before the first paint, so a saved look never flashes the default one. */
export const appearanceScript = `try{var a=JSON.parse(localStorage.getItem("${APPEARANCE_KEY}")||"null");if(a){var r=document.documentElement,o=function(l,v){return l.indexOf(v)>=0?v:null},h=/^#[0-9a-f]{6}$/i,n=function(x,lo,hi){x=Number(x);return x>=lo&&x<=hi},v=o(${JSON.stringify(VISUALS)},a.visual);if(v==="photo"){v=null;var p=a.photo||{},w=JSON.parse(localStorage.getItem("${WALLPAPERS_KEY}")||"[]");for(var k=0;k<w.length;k++){if(w[k]&&w[k].id===p.id&&${PICTURE}.test(w[k].src)){r.style.setProperty("--cf-wall",'url("'+w[k].src+'")');if(h.test(w[k].accent))r.style.setProperty("--cf-wall-accent",w[k].accent);v="photo"}}if(n(p.blur,0,40))r.style.setProperty("--cf-wall-blur",Math.round(p.blur)+"px");if(n(p.dim,0,90))r.style.setProperty("--cf-wall-dim",String(Math.round(p.dim)))}if(v&&v!=="clipforge")r.dataset.visual=v;var i=o(${JSON.stringify(ICON_STYLES)},a.icons);if(i)r.dataset.icons=i;var f=o(${JSON.stringify(FONTS)},a.font);if(f)r.dataset.font=f;var m=o(${JSON.stringify(MOTIONS)},a.motion);if(m)r.dataset.motion=m;var c=a.custom||{};if(h.test(c.main))r.style.setProperty("--cv-main",c.main);if(h.test(c.glow))r.style.setProperty("--cv-glow",c.glow);if(n(c.strength,0,100))r.style.setProperty("--cv-s",String(Math.round(c.strength)))}}catch(e){}`;
