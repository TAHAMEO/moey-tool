"use client";

import { api, apiRaw } from "@/lib/api";

type Speech = { voice: { ready: boolean; download_mb: number; label: string }; ears: { ready: boolean; download_mb: number }; getting: Record<string, string> };
export type { Speech };

let context: AudioContext | null = null;
export function audio(): AudioContext {
  context ??= new AudioContext();
  return context;
}

/** Browsers let a page make sound only after a click or a key; the first one wakes it up. */
export function wakeSound() {
  const go = () => { void audio().resume(); };
  window.addEventListener("pointerdown", go, { once: true });
  window.addEventListener("keydown", go, { once: true });
  return () => { window.removeEventListener("pointerdown", go); window.removeEventListener("keydown", go); };
}

/** Reads text aloud, a sentence at a time so it starts soon. `level` follows the voice, for the mouth. */
export class Speaker {
  private stopped = 0;
  private source: AudioBufferSourceNode | null = null;
  constructor(private level: { current: number }, private ready: () => boolean) {}

  stop() {
    this.stopped++;
    try { this.source?.stop(); } catch { /* already over */ }
    this.source = null;
    this.level.current = -1;
    window.speechSynthesis?.cancel();
  }

  async say(text: string): Promise<void> {
    this.stop();
    const run = this.stopped;
    const plain = text.replace(/\*\*/g, "").replace(/https?:\/\/\S+/g, "").replace(/\n+/g, ". ").trim();
    if (!plain) return;
    if (!this.ready()) return this.browser(plain, run);
    const parts = pieces(plain);
    const get = (i: number) => (i < parts.length ? apiRaw("/companion/speak", JSON.stringify({ text: parts[i] }), "application/json").catch(() => null) : null);
    let next = get(0);
    for (let i = 0; i < parts.length && run === this.stopped; i++) {
      const answer = await next;
      next = get(i + 1);
      if (run !== this.stopped) return;
      if (!answer) return this.browser(parts.slice(i).join(" "), run); // the voice isn't there: the computer's own
      if (answer.status === 200) await this.play(await answer.arrayBuffer(), run);
    }
    if (run === this.stopped) this.level.current = -1;
  }

  private async play(data: ArrayBuffer, run: number) {
    const ctx = audio();
    if (ctx.state === "suspended") await Promise.race([ctx.resume(), new Promise((r) => setTimeout(r, 300))]);
    if (ctx.state !== "running" || run !== this.stopped) return;
    const buffer = await ctx.decodeAudioData(data);
    if (run !== this.stopped) return;
    const source = ctx.createBufferSource(), meter = ctx.createAnalyser();
    meter.fftSize = 512;
    source.buffer = buffer;
    source.connect(meter).connect(ctx.destination);
    this.source = source;
    const wave = new Float32Array(meter.fftSize);
    await new Promise<void>((done) => {
      let frame = 0;
      const follow = () => {
        meter.getFloatTimeDomainData(wave);
        let sum = 0;
        for (const v of wave) sum += v * v;
        const now = Math.min(1, Math.sqrt(sum / wave.length) * 4.5), was = Math.max(0, this.level.current);
        this.level.current = was + (now - was) * (now > was ? 0.6 : 0.3);
        frame = requestAnimationFrame(follow);
      };
      source.onended = () => { cancelAnimationFrame(frame); done(); };
      source.start();
      follow();
    });
  }

  private browser(text: string, run: number): Promise<void> {
    const voices = window.speechSynthesis;
    if (!voices) return Promise.resolve();
    return new Promise((done) => {
      const line = new SpeechSynthesisUtterance(text);
      line.lang = "en-US";
      const over = () => { clearTimeout(limit); done(); };
      const limit = setTimeout(over, 3000 + text.length * 110); // some browsers never say it is over
      line.onend = over;
      line.onerror = over;
      if (run === this.stopped) voices.speak(line); else over();
    });
  }
}

function pieces(text: string): string[] {
  const out: string[] = [];
  for (const s of text.match(/[^.!?]+[.!?]*\s*/g) ?? [text]) {
    if (out.length && out[out.length - 1].length + s.length < 90) out[out.length - 1] += s;
    else out.push(s);
  }
  return out.map((s) => s.trim()).filter((s) => /\w/.test(s)).slice(0, 14);
}

const RATE = 16000;

function toWav(blocks: Float32Array[], rate: number): Blob {
  const total = blocks.reduce((n, b) => n + b.length, 0), all = new Float32Array(total);
  let at = 0;
  for (const b of blocks) { all.set(b, at); at += b.length; }
  const step = rate / RATE, count = Math.floor(total / step), view = new DataView(new ArrayBuffer(44 + count * 2));
  const word = (o: number, s: string) => { for (let i = 0; i < 4; i++) view.setUint8(o + i, s.charCodeAt(i)); };
  word(0, "RIFF"); view.setUint32(4, 36 + count * 2, true); word(8, "WAVE"); word(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true); view.setUint32(24, RATE, true);
  view.setUint32(28, RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true); word(36, "data"); view.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) { // the mean of the samples each new one stands for, so high sounds don't fold down
    const from = Math.floor(i * step), to = Math.max(from + 1, Math.floor((i + 1) * step));
    let sum = 0;
    for (let k = from; k < to; k++) sum += all[k];
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sum / (to - from))) * 32767, true);
  }
  return new Blob([view], { type: "audio/wav" });
}

/** The microphone, cut into utterances: `heard` gets a WAV each time somebody spoke and paused. */
export class Ears {
  private stream: MediaStream | null = null;
  private node: AudioWorkletNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private before: Float32Array[] = [];
  private speech: Float32Array[] = [];
  private loud = 0;
  private quiet = 0;
  private floor = 0.004;
  private talking = false;
  deaf = false; // while the character itself speaks
  constructor(private heard: (wav: Blob) => void, private speaking: (on: boolean) => void) {}

  get open() { return Boolean(this.stream); }

  async start() {
    if (this.stream) return;
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("This page can't use a microphone. Open CLIPFORGE on the computer it runs on.");
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (err) {
      const name = (err as DOMException).name;
      throw new Error(name === "NotFoundError" ? "I can't find a microphone on this computer."
        : name === "NotAllowedError" ? "Your browser doesn't let me use the microphone. Allow it next to the address bar, then try again." : "The microphone didn't start. Is another program using it?");
    }
    const ctx = audio();
    await ctx.resume();
    await ctx.audioWorklet.addModule("/mic-worklet.js");
    if (!this.stream) return; // switched off meanwhile
    this.source = ctx.createMediaStreamSource(this.stream);
    this.node = new AudioWorkletNode(ctx, "mic-blocks", { numberOfOutputs: 0 });
    this.node.port.onmessage = (e) => this.take(e.data as Float32Array, ctx.sampleRate);
    this.source.connect(this.node);
  }

  stop() {
    this.stream?.getTracks().forEach((t) => t.stop());
    this.source?.disconnect();
    if (this.node) this.node.port.onmessage = null;
    this.stream = this.node = this.source = null;
    this.reset();
  }

  private reset() {
    this.before = []; this.speech = []; this.loud = this.quiet = 0;
    if (this.talking) this.speaking(false);
    this.talking = false;
  }

  private take(block: Float32Array, rate: number) {
    if (this.deaf) return this.reset();
    let sum = 0;
    for (const v of block) sum += v * v;
    const rms = Math.sqrt(sum / block.length), seconds = block.length / rate;
    const isVoice = rms > Math.max(0.01, this.floor * 3.2);
    if (!isVoice) this.floor = Math.min(0.05, this.floor * 0.97 + rms * 0.03);
    if (!this.talking) {
      this.before.push(block);
      while (this.before.length * seconds > 0.45) this.before.shift();
      this.loud = isVoice ? this.loud + seconds : 0;
      if (this.loud < 0.09) return;
      this.talking = true;
      this.speech = this.before;
      this.before = [];
      this.quiet = 0;
      this.speaking(true);
      return;
    }
    this.speech.push(block);
    this.quiet = isVoice ? 0 : this.quiet + seconds;
    const length = this.speech.length * seconds;
    if (this.quiet < 0.85 && length < 20) return;
    if (length >= 20) this.floor = Math.min(0.05, Math.max(this.floor, rms)); // a constant noise, not somebody talking
    const said = this.speech, voiced = length - this.quiet;
    this.reset();
    if (voiced > 0.4) this.heard(toWav(said, rate));
  }
}

export function getSpeech() { return api<Speech>("/companion/speech"); }

/** Downloads what is needed once. Resolves when it is ready. */
export async function fetchPart(what: "voice" | "ears", tell: (s: Speech) => void): Promise<void> {
  await api(`/companion/speech/${what}`, { method: "POST" });
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    const now = await getSpeech();
    tell(now);
    const state = now.getting[what];
    if (state?.startsWith("failed: ")) throw new Error(state.slice(8));
    if (state !== "running") return;
  }
}
