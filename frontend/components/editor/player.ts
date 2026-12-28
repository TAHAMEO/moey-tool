// Plays the project in the browser: real video and sound, moved, coloured and mixed much like the export. What is too heavy to do
// thirty times a second (cut-out people, heavy effects) is only in the exact picture, which comes back as soon as playing stops.

import { type Doc, type Item, type Options, allItems, clamp, endOf, lengthOf, poseAt, sourceTime, speedAt, valueAt } from "./model";
import { type Sprite, factsOf, playUrl, sprite, table } from "./state";

const VERT = "attribute vec2 p;varying vec2 v;void main(){v=vec2(p.x*.5+.5,.5-p.y*.5);gl_Position=vec4(p,0.,1.);}";
const FRAG = `precision highp float;varying vec2 v;uniform sampler2D im,lut,mk;uniform float useLut,useKey,useMask,similar,smooth_,spill;uniform vec3 key;uniform vec4 crop;
vec3 look(vec3 c){float b=c.b*32.;float b0=floor(b),b1=min(b0+1.,32.);vec2 uv=vec2(c.r*32.+.5,(c.g*32.+.5)/33.);
return mix(texture2D(lut,vec2((uv.x+b0*33.)/1089.,uv.y)).rgb,texture2D(lut,vec2((uv.x+b1*33.)/1089.,uv.y)).rgb,b-b0);}
vec2 uvOf(vec3 c){return vec2(-.1146*c.r-.3854*c.g+.5*c.b,.5*c.r-.4542*c.g-.0458*c.b);}
void main(){vec2 at=vec2(mix(crop.x,1.-crop.z,v.x),mix(crop.y,1.-crop.w,v.y));vec4 c=texture2D(im,at);float a=c.a;vec3 rgb=c.a>0.?c.rgb/max(c.a,.001):c.rgb;
if(useKey>.5){float d=distance(uvOf(rgb),uvOf(key));a*=clamp((d-similar)/max(smooth_,.004),0.,1.);float g=max(rgb.g-max(rgb.r,rgb.b),0.);if(key.g>max(key.r,key.b))rgb.g-=g*spill;else{float q=max(rgb.b-max(rgb.r,rgb.g),0.);rgb.b-=q*spill;}}
if(useLut>.5)rgb=look(clamp(rgb,0.,1.));if(useMask>.5)a*=texture2D(mk,v).a;gl_FragColor=vec4(rgb*a,a);}`;

class Paint {
  canvas = document.createElement("canvas");
  gl: WebGLRenderingContext | null;
  u: Record<string, WebGLUniformLocation | null> = {};
  tex: WebGLTexture[] = [];
  held: (unknown | null)[] = [null, null];
  constructor() {
    const gl = (this.gl = this.canvas.getContext("webgl", { premultipliedAlpha: true, preserveDrawingBuffer: true }));
    if (!gl) return;
    const make = (kind: number, src: string) => { const s = gl.createShader(kind)!; gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const p = gl.createProgram()!;
    gl.attachShader(p, make(gl.VERTEX_SHADER, VERT)); gl.attachShader(p, make(gl.FRAGMENT_SHADER, FRAG)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { this.gl = null; return; }
    gl.useProgram(p);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const at = gl.getAttribLocation(p, "p");
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0);
    for (const n of ["im", "lut", "mk", "useLut", "useKey", "useMask", "similar", "smooth_", "spill", "key", "crop"]) this.u[n] = gl.getUniformLocation(p, n);
    for (let i = 0; i < 3; i++) {
      const t = gl.createTexture()!;
      gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t);
      for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
      this.tex.push(t);
    }
    gl.uniform1i(this.u.im, 0); gl.uniform1i(this.u.lut, 1); gl.uniform1i(this.u.mk, 2);
  }
  draw(im: TexImageSource, w: number, h: number, o: { lut?: ImageBitmap; mask?: HTMLImageElement; chroma?: Item["chroma"]; crop?: Item["crop"] }): HTMLCanvasElement | null {
    const gl = this.gl;
    if (!gl) return null;
    if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; }
    gl.viewport(0, 0, w, h);
    const load = (n: number, src: TexImageSource) => { gl.activeTexture(gl.TEXTURE0 + n); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src); };
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    load(0, im);
    if (o.lut && this.held[0] !== o.lut) { gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); load(1, o.lut); this.held[0] = o.lut; }
    if (o.mask && this.held[1] !== o.mask) { load(2, o.mask); this.held[1] = o.mask; }
    gl.uniform1f(this.u.useLut, o.lut ? 1 : 0); gl.uniform1f(this.u.useMask, o.mask ? 1 : 0); gl.uniform1f(this.u.useKey, o.chroma ? 1 : 0);
    if (o.chroma) {
      const c = o.chroma.colour;
      gl.uniform3f(this.u.key, parseInt(c.slice(1, 3), 16) / 255, parseInt(c.slice(3, 5), 16) / 255, parseInt(c.slice(5, 7), 16) / 255);
      gl.uniform1f(this.u.similar, (8 + o.chroma.similar * 0.85) / 255); gl.uniform1f(this.u.smooth_, (2 + o.chroma.smooth * 0.8) / 255); gl.uniform1f(this.u.spill, o.chroma.spill / 100);
    }
    const c = o.crop ?? { l: 0, t: 0, r: 0, b: 0 };
    gl.uniform4f(this.u.crop, c.l, c.t, c.r, c.b);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    return this.canvas;
  }
}

const POINT = ["exposure", "brightness", "contrast", "highlights", "shadows", "whites", "blacks", "fade", "temperature", "tint", "vibrance", "saturation", "hue", "curves", "mixer", "wheels", "look", "look_amount", "lut", "lut_amount"];
const colourOf = (it: Item) => (it.colour && Object.keys(it.colour).some((k) => POINT.includes(k)) ? Object.fromEntries(Object.entries(it.colour).filter(([k]) => POINT.includes(k))) : null);

type Media = { el: HTMLVideoElement | HTMLAudioElement; gain: GainNode; eq: BiquadFilterNode[]; pan: StereoPannerNode; used: number; asset: string; still: HTMLCanvasElement | null; at: number };
type Look = { im?: HTMLImageElement; info?: Sprite; said?: ({ im: HTMLImageElement; info: Sprite } | undefined)[]; saidKey?: string; lut?: ImageBitmap; lutKey?: string; spriteKey?: string };

export class Player {
  playing = false;
  time = 0;
  rate = 1;
  loop: [number, number] | null = null;
  doc: Doc;
  onTime: (t: number, playing: boolean) => void = () => undefined;
  /** Whether the canvas shows this run's picture already; until then the exact still stays on the screen. */
  shown = false;
  private media = new Map<string, Media>();
  private looks = new Map<string, Look>();
  private ctx: AudioContext | null = null;
  private master: GainNode | null = null;
  private paint: Paint | null = null;
  private raf = 0;
  private began = { wall: 0, at: 0 };
  private held = 0;
  private told = 0;
  private readied = 0;
  private light = new Map<string, number>();
  private shade: HTMLCanvasElement | null = null;
  meter: AnalyserNode | null = null;

  constructor(private id: string, doc: Doc, private options: Options | null, private canvas: HTMLCanvasElement) { this.doc = doc; }

  update(doc: Doc, options: Options | null) { this.doc = doc; this.options = options; if (this.playing) this.prepare(); }
  /** A light copy of this file is ready now. */
  renew(asset: string) { this.light.set(asset, Date.now()); for (const [k, m] of this.media) if (m.asset === asset) this.drop(k); }

  private drop(id: string) {
    const m = this.media.get(id);
    if (!m) return;
    m.el.pause(); m.el.removeAttribute("src"); m.el.load(); m.gain.disconnect(); m.pan.disconnect();
    this.media.delete(id);
  }

  close() { this.stop(); for (const id of [...this.media.keys()]) this.drop(id); void this.ctx?.close(); this.ctx = null; }

  private get(it: Item): Media {
    let m = this.media.get(it.id);
    if (m && m.asset !== it.asset) { this.drop(it.id); m = undefined; }
    if (!m) {
      const ctx = this.ctx!;
      const el = document.createElement(it.type === "audio" ? "audio" : "video") as HTMLVideoElement;
      el.src = playUrl(it.asset!, this.light.get(it.asset!));
      el.preload = "auto"; (el as HTMLVideoElement).playsInline = true;
      const gain = ctx.createGain(), pan = ctx.createStereoPanner();
      const eq = (["lowshelf", "peaking", "highshelf"] as const).map((type, i) => { const f = ctx.createBiquadFilter(); f.type = type; f.frequency.value = [160, 1200, 5000][i]; return f; });
      ctx.createMediaElementSource(el).connect(eq[0]).connect(eq[1]).connect(eq[2]).connect(pan).connect(gain).connect(this.master!);
      m = { el, gain, eq, pan, used: 0, asset: it.asset!, still: null, at: -1 };
      this.media.set(it.id, m);
    }
    m.used = performance.now();
    return m;
  }

  /** The pictures of words, shapes and photos, and the colour tables, are fetched before they are needed. */
  prepare() {
    const width = Math.min(960, this.canvas.width || 540);
    for (const tr of this.doc.tracks) for (const it of tr.items) {
      if (it.type === "audio" || endOf(it) < this.time - 0.5 || it.start > this.time + 20) continue;
      const look = this.looks.get(it.id) ?? {};
      this.looks.set(it.id, look);
      const colour = it.type === "video" || it.type === "adjust" ? colourOf(it) : null;
      const lutKey = colour ? JSON.stringify(colour) : "";
      if (look.lutKey !== lutKey) { look.lutKey = lutKey; if (!colour) look.lut = undefined; else void table(colour).then((b) => { if (look.lutKey === lutKey) look.lut = b; }, () => undefined); }
      if (it.type === "adjust" || (it.type === "video" && !it.mask)) { if (it.type === "video") look.im = undefined; continue; }
      const { x: _a, y: _b, rotate: _c, start: _d, opacity: _e, keyframes: _f, ...rest } = it;
      const key = JSON.stringify(rest);
      if (it.said?.length && it.lit && it.start < this.time + 8 && look.saidKey !== key) {  // captions in which the spoken word stands out: a picture for every word
        look.saidKey = key; look.said = [];
        it.said.forEach((at, n) => void sprite(this.id, this.doc, it.id, width, clamp(at + 0.13, 0, it.duration)).then((s) => {
          if (look.saidKey !== key || !s.image) return;
          const im = new Image(); im.src = s.image; im.onload = () => { if (look.saidKey === key) look.said![n] = { im, info: s }; };
        }, () => { look.saidKey = undefined; }));
      }
      if (look.spriteKey === key) continue;
      look.spriteKey = key;
      void sprite(this.id, this.doc, it.id, width).then((s) => {
        if (look.spriteKey !== key) return;
        look.info = s;
        if (!s.image) { look.im = undefined; return; }
        const im = new Image(); im.src = s.image; im.onload = () => { if (look.spriteKey === key) look.im = im; };
      }, () => { look.spriteKey = undefined; });
    }
  }

  async play(from = this.time) {
    const end = this.loop?.[1] ?? lengthOf(this.doc);
    this.time = from >= end - 0.03 ? (this.loop?.[0] ?? 0) : from;
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.master = this.ctx.createGain();
      this.meter = this.ctx.createAnalyser(); this.meter.fftSize = 1024;
      this.master.connect(this.meter).connect(this.ctx.destination);
    }
    await this.ctx.resume();
    this.paint ??= new Paint();
    this.prepare();
    this.playing = true; this.shown = false;
    this.began = { wall: performance.now(), at: this.time };
    this.step();
  }

  stop() {
    this.playing = false;
    cancelAnimationFrame(this.raf);
    for (const m of this.media.values()) m.el.pause();
    this.onTime(this.time, false);
  }

  seek(t: number) { this.time = Math.max(0, t); this.began = { wall: performance.now(), at: this.time }; }

  private step = () => {
    if (!this.playing) return;
    const now = performance.now(), before = this.time;
    this.time = this.began.at + ((now - this.began.wall) / 1000) * this.rate;
    const end = this.loop?.[1] ?? lengthOf(this.doc);
    if (this.time >= end) {
      if (this.loop) this.seek(this.loop[0]);
      else { this.time = Math.max(0, end - 0.001); this.stop(); return; }
    }
    // a video that is still loading or jumping: the clock waits for it, so picture and sound never run apart
    const wait = this.late() && now - (this.held || now) < 8000;
    this.held = this.late() ? this.held || now : 0;
    if (wait) { this.time = Math.min(this.time, Math.max(before, this.began.at)); this.began = { wall: now, at: this.time }; }  // it truly stands: a jump must not chase a moving moment
    this.sound(now, wait);
    if (this.collect() || now - (this.held || now) > 4000) { this.draw(); this.shown = true; }  // while a picture is missing the last one stays: never black
    if (now - this.readied > 2000) { this.readied = now; this.prepare(); }
    if (now - this.told > 45) { this.told = now; this.onTime(this.time, true); }
    this.raf = requestAnimationFrame(this.step);
  };

  /** Takes the newest picture out of every video that shows now (at most 960 wide). False: one of them has never had a picture. */
  private collect(): boolean {
    let all = true;
    const need = new Set<string>();
    for (const { it } of this.showing(this.time)) if (it.type === "video") need.add(it.id);
    for (const [id, m] of this.media) {
      const el = m.el as HTMLVideoElement;
      if (!el.videoWidth || el.readyState < 2 || el.seeking || el.currentTime === m.at || !(need.has(id) || !m.still)) continue;
      const q = Math.min(1, 960 / Math.max(el.videoWidth, el.videoHeight)), w = Math.max(2, Math.round(el.videoWidth * q)), h = Math.max(2, Math.round(el.videoHeight * q));
      m.still ??= document.createElement("canvas");
      if (m.still.width !== w || m.still.height !== h) { m.still.width = w; m.still.height = h; }
      try { m.still.getContext("2d")!.drawImage(el, 0, 0, w, h); m.at = el.currentTime; } catch { /* next time */ }
    }
    for (const id of need) { const m = this.media.get(id); if (!m?.still && !m?.el.error) all = false; }
    return all;
  }

  /** Whether something that should be seen or heard now isn't there yet. */
  private late(): boolean {
    for (const tr of this.doc.tracks) if (!tr.hidden) for (const it of tr.items) {
      if ((it.type !== "video" && it.type !== "audio") || it.hidden || it.reverse || this.time < it.start || this.time >= endOf(it)) continue;
      const el = this.media.get(it.id)?.el;
      if (!el) return true;
      if (!el.error && (el.readyState < 2 || el.seeking)) return true;
    }
    return false;
  }

  private sound(now: number, wait: boolean) {
    const t = this.time, ctx = this.ctx!;
    this.master!.gain.value = this.doc.master.volume;
    // music that steps back while somebody speaks
    const speaking = this.doc.tracks.some((tr) => !tr.muted && !tr.hidden && tr.items.some((i) => !i.hidden && !i.muted && !i.sound?.duck && (i.type === "audio" || (i.type === "video" && factsOf(i.asset)?.has_audio)) && t >= i.start && t < endOf(i)));
    const live = new Set<string>();
    for (const tr of this.doc.tracks) for (const it of tr.items) {
      if (!it.asset || it.type === "image" || it.hidden || tr.hidden) continue;
      if (t < it.start - 1.2 || t >= endOf(it) + 0.4) continue;
      if (it.asset.startsWith("icon:") || it.asset.startsWith("background:")) continue;
      const m = this.get(it);
      live.add(it.id);
      const local = t - it.start, inside = local >= 0 && local < it.duration;
      const want = sourceTime(it, clamp(local, 0, it.duration));
      const speed = speedAt(it, clamp(local, 0, it.duration)) * this.rate;
      if (wait || !inside || it.freeze || it.reverse || speed > 8 || speed < 0.07) {
        if (!m.el.paused) m.el.pause();
        if (Math.abs(m.el.currentTime - want) > (it.reverse ? 0.08 : wait ? 0.12 : 0.02) && !m.el.seeking) m.el.currentTime = want;
      } else {
        const off = m.el.currentTime - want;
        const rate = clamp(speed * (Math.abs(off) > 0.03 && Math.abs(off) < 0.25 ? 1 - clamp(off, -0.2, 0.2) * 0.8 : 1), 0.0625, 16);
        if (Math.abs(m.el.playbackRate - rate) > 0.004) m.el.playbackRate = rate;
        m.el.preservesPitch = it.sound?.keep_pitch !== false;
        if (Math.abs(off) > 0.25 && !m.el.seeking) m.el.currentTime = want;
        if (m.el.paused) void m.el.play().catch(() => undefined);
      }
      let v = inside && !it.muted && !tr.muted && !it.reverse ? valueAt(this.options, it, "volume", local) : 0;
      if (it.fade_in && local < it.fade_in) v *= clamp(local / it.fade_in, 0, 1);
      if (it.fade_out && it.duration - local < it.fade_out) v *= clamp((it.duration - local) / it.fade_out, 0, 1);
      if (it.sound?.duck && speaking) v *= 0.25;
      m.gain.gain.setTargetAtTime(v, ctx.currentTime, it.sound?.duck ? 0.12 : 0.012);
      const s = it.sound ?? {};
      [s.bass, s.mid, s.treble].forEach((g, i) => { m.eq[i].gain.value = ((g ?? 0) / 100) * 12; });
      m.pan.pan.value = (s.pan ?? 0) / 100;
    }
    for (const [id, m] of this.media) if (!live.has(id)) { if (!m.el.paused) m.el.pause(); m.gain.gain.value = 0; if (now - m.used > 15000) this.drop(id); }
  }

  /** The items that show at ``t`` with how strong and how far moved they are: transitions as in the export, the unusual ones as a dissolve. */
  private *showing(t: number): Generator<{ it: Item; k: number; dx: number; dy: number; scale: number; veil?: string }> {
    for (const tr of this.doc.tracks) {
      if (tr.type !== "visual" || tr.hidden) continue;
      const items = tr.items.filter((i) => !i.hidden), done = new Set<string>();
      for (let n = 1; n < items.length; n++) {
        const a = items[n - 1], b = items[n], m = b.transition;
        if (!m || Math.abs(endOf(a) - b.start) > 0.08) continue;
        const d = Math.min(m.duration, a.duration, b.duration);
        if (t < b.start - d / 2 || t >= b.start + d / 2) continue;
        const p = (t - b.start) / d + 0.5, one = { dx: 0, dy: 0, scale: 1 };
        done.add(a.id); done.add(b.id);
        const side = /left/.test(m.type) ? [-1, 0] : /right/.test(m.type) ? [1, 0] : /up/.test(m.type) ? [0, -1] : /down/.test(m.type) ? [0, 1] : null;
        if (side) { yield { it: a, k: 1, dx: side[0] * p, dy: side[1] * p, scale: 1 }; yield { it: b, k: 1, dx: -side[0] * (1 - p), dy: -side[1] * (1 - p), scale: 1 }; }
        else if (["black", "white", "flash"].includes(m.type)) yield { it: p < 0.5 ? a : b, k: 1, ...one, veil: `rgba(${m.type === "black" ? "0,0,0" : "255,255,255"},${1 - Math.abs(p - 0.5) * 2})` };
        else { yield { it: a, k: 1, ...one }; yield { it: b, k: p, ...one }; }
      }
      for (const it of items) if (!done.has(it.id) && t >= it.start - 1e-6 && t < endOf(it) - 1e-6) yield { it, k: 1, dx: 0, dy: 0, scale: 1 };
    }
  }

  draw() {
    const g = this.canvas.getContext("2d");
    if (!g) return;
    const W = this.canvas.width, H = this.canvas.height, t = this.time, bg = this.doc.background;
    g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
    if (bg.gradient?.length) {
      const a = ((bg.angle ?? 90) * Math.PI) / 180, l = Math.abs(W * Math.cos(a)) / 2 + Math.abs(H * Math.sin(a)) / 2;
      const f = g.createLinearGradient(W / 2 - Math.cos(a) * l, H / 2 - Math.sin(a) * l, W / 2 + Math.cos(a) * l, H / 2 + Math.sin(a) * l);
      bg.gradient.forEach((c, i) => f.addColorStop(i / (bg.gradient!.length - 1), c));
      g.fillStyle = f;
    } else g.fillStyle = bg.colour || "#000";
    g.fillRect(0, 0, W, H);
    let blurred = bg.type !== "blur";
    for (const { it, k, dx, dy, scale, veil } of this.showing(t)) {
      const local = t - it.start, look = this.looks.get(it.id), pose = poseAt(this.options, it, local);
      const alpha = clamp(valueAt(this.options, it, "opacity", local) * pose.opacity * k, 0, 1);
      if (it.type === "adjust") {
        if (look?.lut && this.paint?.gl) { const done = this.paint.draw(this.canvas, W, H, { lut: look.lut }); if (done) { g.globalAlpha = alpha; g.drawImage(done, 0, 0); g.globalAlpha = 1; } }
        continue;
      }
      let im: CanvasImageSource | null = null, w = 0, h = 0, mx = 0.5, my = 0.5, grown = 1;
      if (it.type === "video") {
        const el = this.media.get(it.id)?.still;
        if (!el) continue;
        const c = it.crop ?? { l: 0, t: 0, r: 0, b: 0 }, vw = el.width * (1 - c.l - c.r), vh = el.height * (1 - c.t - c.b);
        const fit = it.fit ?? "cover", f = (fit === "contain" ? Math.min : Math.max)(W / vw, H / vh);
        [w, h] = fit === "stretch" ? [W, H] : [vw * f, vh * f];
        if (!blurred) { this.behind(g, el, W, H, bg.blur); blurred = true; }
        if ((look?.lut || it.chroma || it.crop || (it.mask && look?.im)) && this.paint?.gl) {
          const q = Math.min(1, 960 / Math.max(vw, vh));
          im = this.paint.draw(el, Math.max(2, Math.round(vw * q)), Math.max(2, Math.round(vh * q)), { lut: look?.lut, mask: it.mask ? look?.im : undefined, chroma: it.chroma, crop: it.crop });
        }
        im ??= el;
        grown = valueAt(this.options, it, "scale", local);
      } else {
        const word = it.lit && it.said ? look?.said?.[it.said.findLastIndex((s) => s <= local + 0.001)] : undefined, shown = word ?? (look?.im && look.info ? { im: look.im, info: look.info } : null);
        if (!shown?.info.w) continue;
        im = shown.im; w = shown.info.w * W; h = shown.info.h! * H; [mx, my] = shown.info.middle!;
        grown = valueAt(this.options, it, "scale", local) / (it.scale || 1);
      }
      const s = grown * pose.scale * scale;
      g.save();
      g.globalAlpha = alpha;
      g.globalCompositeOperation = MODES[it.blend ?? "normal"] ?? "source-over";
      g.translate((valueAt(this.options, it, "x", local) + pose.dx + dx) * W, (valueAt(this.options, it, "y", local) + pose.dy + dy) * H);
      g.rotate(((valueAt(this.options, it, "rotate", local) + pose.angle) * Math.PI) / 180);
      g.scale(s * pose.wide * (it.type === "video" ? valueAt(this.options, it, "stretch_x", local) : 1) * (it.flip_h ? -1 : 1), s * (it.type === "video" ? valueAt(this.options, it, "stretch_y", local) : 1) * (it.flip_v ? -1 : 1));
      if (it.radius && it.type === "video") { const r = it.radius * Math.min(w, h) / 2; g.beginPath(); g.roundRect(-w / 2, -h / 2, w, h, r); g.clip(); }
      try { g.drawImage(im, -w * mx, -h * my, w, h); } catch { /* the video isn't ready */ }
      g.restore();
      if (veil) { g.fillStyle = veil; g.fillRect(0, 0, W, H); }
    }
  }

  private behind(g: CanvasRenderingContext2D, el: HTMLCanvasElement, W: number, H: number, blur: number) {
    this.shade ??= document.createElement("canvas");
    const n = clamp(Math.round(60 - blur * 0.45), 12, 60), c = this.shade;
    c.width = n; c.height = Math.max(4, Math.round((n * H) / W));
    const q = c.getContext("2d")!, f = Math.max(c.width / el.width, c.height / el.height);
    q.drawImage(el, (c.width - el.width * f) / 2, (c.height - el.height * f) / 2, el.width * f, el.height * f);
    q.fillStyle = "rgba(0,0,0,.28)"; q.fillRect(0, 0, c.width, c.height);
    g.imageSmoothingQuality = "high"; g.drawImage(c, 0, 0, W, H);
  }

  /** How loud it is now, 0-1. */
  level(): number {
    if (!this.meter || !this.playing) return 0;
    const a = new Float32Array(this.meter.fftSize);
    this.meter.getFloatTimeDomainData(a);
    return clamp(Math.max(...a.map(Math.abs)), 0, 1);
  }
  /** What has things the player can't show live, for the note under the picture. */
  static simpler(doc: Doc): boolean { return allItems(doc).some((i) => (i.type === "video" && (i.cutout || i.behind || i.skin)) || i.effects?.length || i.stabilise || i.corners || (i.keyframes && Object.keys(i.keyframes).some((k) => k.startsWith("mask_") || k === "blur"))); }
}

const MODES: Record<string, GlobalCompositeOperation> = {
  normal: "source-over", multiply: "multiply", screen: "screen", overlay: "overlay", darken: "darken", lighten: "lighten", dodge: "color-dodge", burn: "color-burn", hard: "hard-light", soft: "soft-light",
  difference: "difference", exclusion: "exclusion", add: "lighter", hue: "hue", saturation: "saturation", color: "color", luminosity: "luminosity",
};
