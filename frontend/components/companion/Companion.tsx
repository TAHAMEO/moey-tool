"use client";

import clsx from "clsx";
import { ArrowUp, Bell, BellRing, Ear, EarOff, Mic, MicOff, Minus, Pencil, Phone, Power, Volume2, VolumeX } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { browserZone } from "@/components/schedule";
import { api, ApiError, apiRaw } from "@/lib/api";
import type { Message } from "@/lib/types";
import { Character, type Mood, type Who } from "./Character";
import { CallCard } from "./CallCard";
import { audio, chime, Ears, fetchPart, getSpeech, Speaker, wakeSound, type Speech } from "./sound";
import { type Heard, OPENERS, type Pace, together } from "./turns";
import "./companion.css";

type Settings = { enabled: boolean; character: Who; name: string; voice: boolean; wake_word: boolean; talk_while_working: boolean; call_by_name: boolean; interrupt: boolean; asleep: boolean; pace: Pace };
type News = { id: string; kind: "ready" | "done" | "posted" | "problem"; text: string; href: string };
type Work = { job_id: string; title: string; now: string; next: string; progress: number; queued: boolean };
type State = { now: string; name: string; settings: Settings; working: Work[]; news: News[]; greeting?: string; left_off?: { text: string; href: string }; tasks?: { who: string; text: string; href?: string | null }[] };
type Words = { text: string; speak: string };
type CallLines = Record<"hello" | "hmm" | "hmm2" | "wait" | "still" | "bye" | "missed" | "screen", Words>;
type Line = { id: number; from: "you" | "it"; text: string; links?: { href: string; label: string }[] };
type Listening = "off" | "name" | "talk";
type PowerWord = "on" | "off" | "back" | "quiet" | "aloud";

const HERE = "Yes?";
const EDGE = 10, PANEL_W = 348;
/** Its size: smaller on a phone. */
const size = () => (typeof window !== "undefined" && window.innerWidth < 640 ? 76 : 104);
const store = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* no storage */ } },
};
/** Tell the settings page and the character about each other's changes. */
export const COMPANION_CHANGED = "cf-companion-changed";

function Text({ text }: { text: string }) {
  return <>{text.split(/(\*\*[^*]+\*\*)/).map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <b key={i}>{p.slice(2, -2)}</b> : p))}</>;
}

export function Companion({ canEdit }: { canEdit: boolean }) {
  const [state, setState] = useState<State | null>(null);
  const [open, setOpen] = useState(false);
  const [away, setAway] = useState(false);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null); // its top left corner
  const [dragging, setDragging] = useState(false);
  const [view, setView] = useState({ w: 1200, h: 800 });
  const [lines, setLines] = useState<Line[]>([]);
  const [tip, setTip] = useState<{ text: string; href?: string; kind?: string } | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [listening, setListening] = useState<Listening>("off");
  const [hears, setHears] = useState(false);
  const [flash, setFlash] = useState<Mood | null>(null);
  const [getting, setGetting] = useState<string | null>(null);
  const [alerts, setAlerts] = useState(false);
  const [call, setCall] = useState<{ since: number | null } | null>(null); // since: picked up
  const [callSmall, setCallSmall] = useState(false);
  const [muted, setMuted] = useState(false);
  const [said, setSaid] = useState({ you: "", it: "" });
  const [feels, setFeels] = useState("");
  const pathname = usePathname();
  const router = useRouter();
  const goTo = useRef(router.push);
  goTo.current = router.push;

  const inCall = useRef(false);
  const callId = useRef(0); // a call that was hung up while something was loading stays hung up
  const hums = useRef(0), asked = useRef(""), half = useRef("");
  const bothLines = useRef<{ en: CallLines; hi: CallLines } | null>(null);
  /** What it says around a call, in the language spoken right now. */
  const callLines = { get current() { return bothLines.current?.[spokenLang.current === "hi" ? "hi" : "en"] ?? null; } };
  const spokenLang = useRef("");
  const pending = useRef("");
  const silence = useRef<ReturnType<typeof setTimeout> | null>(null);
  const home = useRef<{ x: number; y: number } | null>(null);
  const since = useRef<string | null>(null);
  const told = useRef(new Set<string>());
  const step = useRef("");
  const level = useRef(-1);
  const speech = useRef<Speech | null>(null);
  const speaker = useRef<Speaker | null>(null);
  const ears = useRef<Ears | null>(null);
  const mode = useRef<Listening>("off");
  const settings = useRef<Settings | null>(null);
  const nameNow = useRef("");
  const openNow = useRef(false);
  const busyNow = useRef(false);
  const quietTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const tipTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const flashTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const touched = useRef(Date.now());
  const lineId = useRef(0);

  const fit = useCallback((p: { x: number; y: number }) => ({
    x: Math.min(Math.max(EDGE, p.x), Math.max(EDGE, window.innerWidth - size() - EDGE)),
    y: Math.min(Math.max(EDGE, p.y), Math.max(EDGE, window.innerHeight - size() - EDGE)),
  }), []);

  // Where it was left, on any screen size (kept as a share of the window).
  useLayoutEffect(() => {
    const place = () => {
      setView({ w: window.innerWidth, h: window.innerHeight });
      let share = { x: 1, y: 0.72 }; // clear of the message box
      try { share = { ...share, ...JSON.parse(store.get("cf-companion-pos") ?? "{}") }; } catch { /* first time */ }
      const p = fit({ x: share.x * (window.innerWidth - size()), y: share.y * (window.innerHeight - size()) });
      home.current = p;
      setPos(p);
    };
    place();
    setAway(store.get("cf-companion-away") === "1");
    setAlerts(typeof Notification !== "undefined" && Notification.permission === "granted" && store.get("cf-companion-alerts") === "1");
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [fit]);

  const showFlash = useCallback((mood: Mood, ms: number) => {
    setFlash(mood);
    if (flashTimer.current) clearTimeout(flashTimer.current);
    flashTimer.current = setTimeout(() => setFlash(null), ms);
  }, []);

  const showTip = useCallback((words: string, kind?: string, href?: string, ms = 9000) => {
    setTip({ text: words, kind, href });
    if (tipTimer.current) clearTimeout(tipTimer.current);
    tipTimer.current = setTimeout(() => setTip(null), ms);
  }, []);

  const say = useCallback(async (words: string, feeling = "", last = false) => {
    if (!settings.current?.voice && !inCall.current) return;
    if (settings.current?.asleep && !last) return; // switched off: not a word, but "I'm switching off"
    speaker.current ??= new Speaker(level, () => Boolean(speech.current?.voice.ready));
    if (ears.current) ears.current.deaf = true;
    setSpeaking(true);
    const turn = ++sayId.current;
    await speaker.current.say(words, feeling);
    if (turn !== sayId.current) return; // something newer is being said
    setSpeaking(false);
    if (ears.current) setTimeout(() => { if (ears.current && turn === sayId.current) ears.current.deaf = false; }, 160);
    if (ears.current) ears.current.slower = Math.max(1, ears.current.slower * 0.96); // it was let finish: its timing was right
  }, []);
  const sayId = useRef(0);

  const add = useCallback((from: Line["from"], words: string, links?: Line["links"]) => {
    setLines((l) => [...l.slice(-23), { id: ++lineId.current, from, text: words, links }]);
  }, []);

  // ------------------------------------------------------------ listening
  /** 0.8.8: what was said so far, worked out while it waits whether more comes. */
  const look = useCallback(async (wav: Blob) => (await apiRaw(`/companion/listen?wake=false&before=${spokenLang.current}`, wav, "audio/wav")).json() as Promise<Heard>, []);
  const setMode = useCallback((m: Listening) => {
    mode.current = m;
    setListening(m);
    if (ears.current) { ears.current.look = m === "talk" ? look : null; ears.current.pace = settings.current?.pace ?? "normal"; }
  }, [look]);
  const rest = useCallback(() => {
    if (ears.current) { ears.current.patience = 0.85; ears.current.cutIn = null; }
    // The talk is over: listen for the name again, or not at all.
    if (settings.current?.wake_word && !settings.current.asleep) setMode("name");
    else { setMode("off"); ears.current?.stop(); }
    if (home.current) setPos(home.current);
  }, [setMode]);
  const keepTalking = useCallback((ms = 9000) => {
    if (quietTimer.current) clearTimeout(quietTimer.current);
    if (inCall.current) return; // a call has its own patience
    quietTimer.current = setTimeout(() => { if (mode.current === "talk" && !busyNow.current && !inCall.current) rest(); }, ms);
  }, [rest]);

  // ------------------------------------------------------------ a call (0.8.5)
  const hangUp = useCallback(async (words?: Words | null) => {
    if (!inCall.current) return;
    callId.current++;
    if (silence.current) clearTimeout(silence.current);
    pending.current = "";
    if (ears.current) ears.current.cutIn = null;
    if (words) { setSaid({ you: "", it: words.text }); add("it", words.text); setFeels("happy"); await say(words.speak); } else speaker.current?.stop();
    inCall.current = false;
    chime(false);
    setSpeaking(false);
    setCall(null);
    setCallSmall(false);
    setMuted(false);
    setFeels("");
    if (ears.current) { ears.current.mute(false); ears.current.deaf = false; }
    if (spokenLang.current) store.set("cf-companion-lang", spokenLang.current);
    rest();
  }, [add, rest, say]);

  /** Nobody says anything: ask once, then hang up. */
  const waitForWords = useCallback(() => {
    if (silence.current) clearTimeout(silence.current);
    if (!inCall.current) return;
    const mine = callId.current;
    silence.current = setTimeout(async () => {
      if (mine !== callId.current || busyNow.current) return;
      if (ears.current?.hearing) return waitAgain.current(); // in the middle of a sentence
      const still = callLines.current?.still;
      if (still) { setSaid({ you: "", it: still.text }); await say(still.speak); }
      if (mine !== callId.current) return;
      silence.current = setTimeout(() => { if (mine === callId.current && !busyNow.current) void hangUp(callLines.current?.bye); }, 25000);
    }, 40000);
  }, [hangUp, say]);
  const waitAgain = useRef(waitForWords);
  waitAgain.current = waitForWords;

  const send = useCallback(async (words: string, spoken = false, shown = words) => {
    const message = words.trim();
    if (!message || busyNow.current) return;
    busyNow.current = true;
    setBusy(true);
    setText("");
    setTip(null);
    add("you", shown);
    touched.current = Date.now();
    const calling = inCall.current;
    if (speaker.current) speaker.current.startedAt = 0;
    if (calling) { if (silence.current) clearTimeout(silence.current); setSaid({ you: shown, it: "" }); }
    // 0.8.8: a person says "hmm" while thinking; and a pause of seconds feels like a dropped call, so then it says that it needs a moment.
    const thinking = () => busyNow.current && inCall.current && callLines.current;
    const waits = calling ? [
      setTimeout(async () => {
        const lines = inCall.current && callLines.current, silent = !speaker.current?.startedAt;
        if (!lines || !speaker.current || !silent || ears.current?.hearing || (!busyNow.current && hums.current % 2)) return void (hums.current += hums.current % 2);
        const line = hums.current++ % 4 ? lines.hmm2 : lines.hmm; // not after every sentence, unless the answer itself takes long
        if (busyNow.current && ears.current) ears.current.deaf = true;
        await speaker.current.hum(line.speak);
        if (busyNow.current && ears.current) setTimeout(() => { if (busyNow.current && ears.current) ears.current.deaf = false; }, 160);
      }, 550),
      setTimeout(() => { const lines = thinking(); if (lines && !ears.current?.hearing) void say(lines.wait.speak, "thinking"); }, 3600),
    ] : [];
    const post = async (fresh: boolean): Promise<Message> => {
      let id = fresh ? null : store.get("cf-companion-chat");
      if (!id) {
        id = (await api<{ id: string }>("/chat/conversations", { body: { title: "Talks with the assistant" } })).id;
        store.set("cf-companion-chat", id);
      }
      return api<Message>(`/chat/conversations/${id}/messages`, { body: { text: message, timezone: browserZone(), spoken: spoken || calling, heard: spoken ? spokenLang.current : "" } });
    };
    let answer = "", aloud = "", feeling = "", power = "";
    asked.current = "";
    try {
      const reply = await post(false).catch((err) => {
        if (err instanceof ApiError && err.status === 404) return post(true); // that chat was deleted
        throw err;
      });
      answer = reply.content;
      aloud = reply.meta?.speak ?? answer;
      feeling = reply.meta?.mood ?? "";
      power = reply.meta?.power ?? "";
      if (!reply.meta?.actions?.length && reply.meta?.intent !== "order") asked.current = message; // nothing was done, so it can be asked again
      spokenLang.current = reply.meta?.lang ?? spokenLang.current;
      const links = (reply.meta?.cards ?? []).flatMap((c) => c.type === "link" ? [{ href: c.href, label: c.label }]
        : c.type === "job" && c.project_id ? [{ href: `/videos/${c.project_id}`, label: "Open the video" }] : []).slice(0, 2);
      add("it", answer, links);
      const there = (reply.meta?.cards ?? []).find((c) => c.type === "link" && c.go);
      if (there?.type === "link") goTo.current(there.href); // "settings kholo"
      if (reply.meta?.renamed) window.dispatchEvent(new CustomEvent(COMPANION_CHANGED));
      window.dispatchEvent(new CustomEvent("cf-chat-changed"));
    } catch (err) {
      answer = err instanceof Error ? err.message : "Something went wrong. Please try again.";
      add("it", answer);
      showFlash("worried", 5000);
    }
    clearTimeout(waits[1]); // the first one may still fill the moment until the voice is there
    busyNow.current = false;
    setBusy(false);
    if (calling && inCall.current) setSaid({ you: shown, it: answer });
    setFeels(feeling);
    aloud ||= answer;
    // Long lists are for reading; the voice gives the first part.
    const most = calling ? 300 : 420;
    await say(aloud.length > most ? `${aloud.slice(0, most - 40).replace(/[^.!?।\n]*$/, "")} ${callLines.current?.screen.speak ?? "The rest is on the screen."}` : aloud, feeling, power === "off");
    setFeels("");
    if (power === "off") return sleepNow.current();
    if (inCall.current) {
      const next = pending.current;
      pending.current = "";
      if (next) void sendNow.current(next, true);
      else waitForWords();
    } else if (spoken && mode.current === "talk") keepTalking();
  }, [add, keepTalking, say, showFlash, waitForWords]);
  const sendNow = useRef(send);
  sendNow.current = send;

  /** 0.8.6: switched off: no microphone, no voice, nothing on its own. A tap or its written name brings it back. */
  const fallAsleep = useCallback(() => {
    if (settings.current) settings.current = { ...settings.current, asleep: true, wake_word: false };
    setState((s) => (s ? { ...s, settings: { ...s.settings, asleep: true, wake_word: false } } : s));
    if (inCall.current) void hangUp();
    if (quietTimer.current) clearTimeout(quietTimer.current);
    setMode("off");
    ears.current?.stop();
    speaker.current?.stop();
    setSpeaking(false);
    setTip(null);
    setOpen(false);
    openNow.current = false;
    if (home.current) setPos(home.current);
  }, [hangUp, setMode]);
  const sleepNow = useRef(fallAsleep);
  sleepNow.current = fallAsleep;

  /** On, off or only its voice, said to it or pressed. */
  const flip = useCallback(async (what: PowerWord, spoken = "") => {
    if (spoken) add("you", spoken);
    try {
      const done = await api<{ text: string; speak: string; settings: Settings }>("/companion/switch", { method: "POST", body: { what, lang: spokenLang.current } });
      if (what === "off") {
        speaker.current?.stop();
        if (spoken) { add("it", done.text); if (inCall.current) setSaid({ you: spoken, it: done.text }); await say(done.speak, "", true); }
        fallAsleep();
      } else {
        settings.current = { ...settings.current!, ...done.settings };
        setState((s) => (s ? { ...s, settings: { ...s.settings, ...done.settings } } : s));
        if (what === "quiet") { speaker.current?.stop(); setSpeaking(false); }
        if (what === "back") showFlash("happy", 2600);
        else { add("it", done.text); await say(done.speak, "happy"); }
        if (spoken && !inCall.current) keepTalking();
        else if (inCall.current) waitForWords();
      }
      window.dispatchEvent(new CustomEvent(COMPANION_CHANGED));
    } catch (err) {
      add("it", err instanceof ApiError && err.status === 403 ? "Only an admin can change that." : err instanceof Error ? err.message : "That didn't work.");
      if (what === "back") setOpen(true);
    }
  }, [add, fallAsleep, keepTalking, say, showFlash, waitForWords]);
  const flipNow = useRef(flip);
  flipNow.current = flip;

  /** Called by name: it comes to the middle, says it is there, and listens. */
  const come = useCallback(() => {
    setAway(false);
    store.set("cf-companion-away", "0");
    setOpen(true);
    openNow.current = true;
    setPos(fit({ x: window.innerWidth / 2 - size() / 2 + 60, y: window.innerHeight * 0.62 }));
    touched.current = Date.now();
  }, [fit]);

  /** Its name was typed: it hops next to where you write (your words and your place in the text stay yours). */
  const hop = useCallback((near?: DOMRect) => {
    if (settings.current?.asleep) void flipNow.current("back");
    setAway(false);
    store.set("cf-companion-away", "0");
    touched.current = Date.now();
    showFlash("happy", 2600);
    if (!near) { come(); setTimeout(() => input.current?.focus({ preventScroll: true }), 60); return; }
    setPos(fit({ x: near.right - size() - 12, y: near.top - size() - 8 }));
    showTip(HERE, undefined, undefined, 3500);
  }, [come, fit, showFlash, showTip]);

  // Typing its name brings it: in any text box when the text starts with it, or anywhere on the page without one.
  const calledAs = state?.settings.enabled ? state.name : "";
  useEffect(() => {
    const plain = (t: string) => t.normalize("NFC").toLocaleLowerCase();
    const wanted = plain(calledAs).trim();
    if (wanted.length < 2) return;
    let keys = "", last = 0, before = "";
    const typed = (e: Event) => {
      const box = e.target as HTMLInputElement | HTMLTextAreaElement;
      if (!(box instanceof HTMLTextAreaElement || (box instanceof HTMLInputElement && box.type === "text")) || box === input.current || box.dataset.name === "it") return; // where its name is being given
      const now = plain(box.value).trimStart().replace(/^(hey|hi|hello|ok|oye|arre|suno)[\s,]+/, "");
      const starts = (t: string) => t.startsWith(wanted) && !/^[\p{L}\p{M}\p{N}]/u.test(t.slice(wanted.length));
      if (starts(now) && !starts(before)) hop(box.getBoundingClientRect());
      before = now;
    };
    const pressed = (e: KeyboardEvent) => {
      const at = e.target as HTMLElement;
      if (e.ctrlKey || e.metaKey || e.altKey || e.key.length > 2 || at.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName)) return;
      if (Date.now() - last > 2500) keys = "";
      last = Date.now();
      keys = (keys + plain(e.key)).slice(-60);
      if (keys.endsWith(wanted)) { keys = ""; hop(); }
    };
    document.addEventListener("input", typed);
    document.addEventListener("keydown", pressed);
    return () => { document.removeEventListener("input", typed); document.removeEventListener("keydown", pressed); };
  }, [calledAs, hop]);

  const heard = useCallback(async (wav: Blob, already?: Heard) => {
    const byName = mode.current === "name";
    if (mode.current === "off" || (busyNow.current && !inCall.current)) return;
    if (quietTimer.current) clearTimeout(quietTimer.current); // working out what was said is not silence
    if (silence.current) clearTimeout(silence.current);
    const mine = callId.current;
    try {
      const got = already && !byName ? already : await (await apiRaw(`/companion/listen?wake=${byName}&before=${spokenLang.current}`, wav, "audio/wav")).json() as Heard;
      if (byName && !got.called) return;
      if (got.language) spokenLang.current = got.language;
      if (got.power) { // "so jao", "chup raho", "switch off"
        if (mine === callId.current) void flipNow.current(got.power as PowerWord, got.shown || got.text);
        return;
      }
      if (inCall.current) {
        if (mine !== callId.current) return;
        if (got.ends) return void hangUp(callLines.current?.bye);
        if (!got.text && !got.called) return waitForWords();
        const joined = got.text ? together(half.current, got.text) : "", words = joined || nameNow.current; // the first half was answered too soon: it is asked again, whole
        half.current = "";
        if (joined !== got.text) got.shown = "";
        if (busyNow.current) pending.current = `${pending.current} ${words}`.trim(); // said while it was thinking: next
        else void sendNow.current(words, true, got.shown || words);
        return;
      }
      if (byName && got.ends) { // "Raja, bye": it goes back to waiting for its name
        setOpen(false); speaker.current?.stop();
        return;
      }
      if (byName && settings.current?.call_by_name) return void startNow.current(got.text, got.shown);
      if (!got.called && !got.text) return keepTalking();
      if (byName) { come(); setMode("talk"); }
      keepTalking();
      if (got.ends) return rest();
      if (got.text) void sendNow.current(got.text, true, got.shown || got.text);
      else { showFlash("happy", 1800); add("it", HERE); await say(HERE); keepTalking(); }
    } catch (err) {
      if (err instanceof ApiError && err.code === "bad_sound") return inCall.current ? waitForWords() : keepTalking();
      const why = err instanceof Error ? err.message : "I couldn't hear that.";
      add("it", why);
      if (inCall.current) return void hangUp({ text: why, speak: why });
      setMode("off");
      ears.current?.stop();
    }
  }, [add, come, hangUp, keepTalking, rest, say, setMode, showFlash, waitForWords]);
  const heardNow = useRef(heard);
  heardNow.current = heard;

  const listen = useCallback(async (m: "name" | "talk") => {
    try {
      if (!speech.current?.ears.ready) speech.current = await getSpeech();
      if (!speech.current.ears.ready) {
        setGetting(`Getting my ears ready (${speech.current.ears.download_mb} MB, only this once)…`);
        await fetchPart("ears", (s) => { speech.current = s; });
        setGetting(null);
      }
      ears.current ??= new Ears((w, already) => void heardNow.current(w, already), (on) => { setHears(on); if (on && mode.current === "talk") keepTalking(30000); });
      await ears.current.start();
      store.set("cf-companion-mic", "");
      setMode(m);
      if (m === "talk") keepTalking(12000);
      return true;
    } catch (err) {
      setGetting(null);
      setMode("off");
      const why = err instanceof Error ? err.message : "The microphone didn't start.";
      if (m === "talk") { add("it", why); setOpen(true); }
      else if (store.get("cf-companion-mic") !== why) showTip(why, "problem"); // said once, not at every page
      store.set("cf-companion-mic", why);
      return false;
    }
  }, [add, keepTalking, setMode, showTip]);

  /** Called by name or with the phone button: it picks up and the two of you talk until somebody hangs up. */
  const startCall = useCallback(async (first = "", shown = first) => {
    if (inCall.current) return;
    const mine = ++callId.current;
    const gone = () => mine !== callId.current;
    inCall.current = true;
    setCall({ since: null });
    setCallSmall(false);
    setSaid({ you: shown, it: "" });
    setOpen(false);
    setTip(null);
    setAway(false);
    store.set("cf-companion-away", "0");
    if (quietTimer.current) clearTimeout(quietTimer.current);
    try {
      await Promise.race([audio().resume(), new Promise((r) => setTimeout(r, 400))]);
      spokenLang.current ||= store.get("cf-companion-lang") ?? "";
      const lines = api<{ en: CallLines; hi: CallLines }>(`/companion/call?${new URLSearchParams({ tz: browserZone(), ...(first ? {} : { hello: "true" }) })}`);
      if (!speech.current?.ears.ready || !speech.current.voice.ready) speech.current = await getSpeech();
      for (const part of ["ears", "voice"] as const) {
        if (gone()) return;
        if (speech.current[part].ready) continue;
        setGetting(`Getting my ${part} ready (${speech.current[part].download_mb} MB, only this once)…`);
        await fetchPart(part, (x) => { speech.current = x; });
      }
      setGetting(null);
      if (gone()) return;
      if (!(await listen("talk")) || gone()) { if (!gone()) void hangUp(); return; }
      ears.current!.patience = 0.62;
      if (settings.current?.interrupt) ears.current!.cutIn = {
        maybe: (on) => speaker.current?.duck(on),
        yes: () => {
          // Cut off right at its first words: the person wasn't finished. From now on it waits a little longer.
          const began = speaker.current?.startedAt ?? 0;
          if (began && Date.now() - began < 1600 && ears.current) { ears.current.slower = Math.min(1.9, ears.current.slower * 1.3); half.current = asked.current; }
          sayId.current++; speaker.current?.stop(); setSpeaking(false);
        },
      };
      bothLines.current = await lines;
      if (gone()) return;
      setCall({ since: Date.now() });
      chime(true);
      speaker.current ??= new Speaker(level, () => Boolean(speech.current?.voice.ready));
      const ready = () => { // after what it says first, not before
        speaker.current?.keep(OPENERS[spokenLang.current === "hi" ? "hi" : "en"], "happy");
        speaker.current?.keep([callLines.current!.hmm, callLines.current!.hmm2, callLines.current!.wait].map((l) => l.speak));
      };
      if (first) { ready(); return void sendNow.current(first, true, shown); }
      const hello = callLines.current!.hello;
      add("it", hello.text);
      setSaid({ you: "", it: hello.text });
      setFeels("happy");
      const greeting = say(hello.speak, "happy");
      setTimeout(ready, 1500);
      await greeting;
      setFeels("");
      waitForWords();
    } catch (err) {
      setGetting(null);
      if (gone()) return;
      add("it", err instanceof Error ? err.message : "The call didn't work.");
      setOpen(true);
      void hangUp();
    }
  }, [add, hangUp, listen, say, waitForWords]);
  const startNow = useRef(startCall);
  startNow.current = startCall;

  function mute() {
    const on = !muted;
    setMuted(on);
    ears.current?.mute(on);
  }

  const save = useCallback(async (patch: Partial<Settings>) => {
    if (settings.current) settings.current = { ...settings.current, ...patch };
    setState((s) => (s ? { ...s, settings: { ...s.settings, ...patch } } : s));
    try {
      await api("/settings/companion", { method: "PATCH", body: patch });
      window.dispatchEvent(new CustomEvent(COMPANION_CHANGED));
    } catch (err) {
      add("it", err instanceof Error ? err.message : "I couldn't save that.");
    }
  }, [add]);

  const [naming, setNaming] = useState(false);
  async function rename(to: string) {
    setNaming(false);
    const given = to.trim();
    if (!state || given === state.name) return;
    nameNow.current = ""; // it says so itself, below
    await save({ name: given });
    const next = await refresh(true).catch(() => null);
    const hello = `I'm ${next?.name ?? given} now. Write or say my name and I'll come.`;
    showFlash("happy", 3000);
    add("it", hello);
    void say(hello);
  }

  async function toggleVoice() {
    const on = !settings.current?.voice;
    speaker.current?.stop();
    setSpeaking(false);
    await save({ voice: on });
    if (!on) return;
    await audio().resume();
    try {
      speech.current = await getSpeech();
      if (!speech.current.voice.ready) {
        setGetting(`Getting my voice (${speech.current.voice.download_mb} MB, only this once)…`);
        await fetchPart("voice", (s) => { speech.current = s; });
      }
      setGetting(null);
      void say(`Hi! I'm ${state?.name ?? "here"}. This is my voice.`);
    } catch (err) {
      setGetting(null);
      add("it", err instanceof Error ? err.message : "I couldn't get my voice.");
    }
  }

  async function toggleMic() {
    if (mode.current === "talk") return rest();
    await listen("talk");
  }

  async function toggleAlerts() {
    if (alerts) { store.set("cf-companion-alerts", "0"); setAlerts(false); return; }
    const answer = typeof Notification === "undefined" ? "denied" : await Notification.requestPermission();
    if (answer !== "granted") { add("it", "Your browser blocks notifications for this page. Allow them next to the address bar, then press the bell again."); return; }
    store.set("cf-companion-alerts", "1");
    setAlerts(true);
    new Notification(state?.name ?? "CLIPFORGE", { body: "I'll tell you here when something is ready." });
  }

  // ------------------------------------------------------------ what is going on

  const refresh = useCallback(async (full: boolean) => {
    const query = new URLSearchParams({ tz: browserZone(), ...(full ? { full: "true" } : {}), ...(since.current ? { since: since.current } : {}) });
    const next = await api<State>(`/companion?${query}`);
    since.current = next.now;
    settings.current = next.settings;
    if (ears.current) ears.current.pace = next.settings.pace;
    nameNow.current = next.name;
    setState((s) => ({ ...s, ...next, greeting: next.greeting ?? s?.greeting, tasks: next.tasks ?? s?.tasks }));
    const fresh = next.news.filter((n) => !told.current.has(n.id));
    fresh.forEach((n) => told.current.add(n.id));
    const last = fresh[fresh.length - 1];
    if (last && next.settings.asleep) fresh.forEach((n) => add("it", n.text, [{ href: n.href, label: n.kind === "posted" ? "See the post" : "Open" }])); // to read when it is back
    else if (last) {
      const words = fresh.length > 1 && fresh.every((n) => n.kind === last.kind) ? `${last.text} And ${fresh.length - 1} more like it.` : last.text;
      fresh.forEach((n) => add("it", n.text, [{ href: n.href, label: n.kind === "posted" ? "See the post" : "Open" }]));
      if (!openNow.current) showTip(words, last.kind, last.href, 14000);
      showFlash(last.kind === "problem" ? "worried" : "happy", 7000);
      if (!busyNow.current && !inCall.current && !ears.current?.hearing) void say(words);
      if (document.hidden && store.get("cf-companion-alerts") === "1" && typeof Notification !== "undefined" && Notification.permission === "granted") {
        const note = new Notification(next.name, { body: words, tag: last.id });
        note.onclick = () => { window.focus(); note.close(); };
      }
    }
    // "Now I'm …, next I'll …": once per step
    const work = next.working.find((w) => !w.queued);
    const at = work ? `${work.job_id}:${work.now}` : "";
    if (work && at !== step.current && !last && next.settings.talk_while_working && !next.settings.asleep) {
      const words = `I'm ${work.now} for “${work.title}”.${work.next ? ` Next: ${work.next}.` : ""}`;
      if (step.current || !openNow.current) showTip(words, "work", undefined, 7000);
      if (step.current && !busyNow.current && mode.current !== "talk" && !inCall.current) void say(words);
    }
    step.current = at;
    if (next.left_off) { // once, after a while away: where the two of you stopped
      add("it", next.left_off.text, [{ href: next.left_off.href, label: "Go on there" }]);
      showTip(next.left_off.text, undefined, next.left_off.href, 16000);
      showFlash("happy", 4000);
      if (!busyNow.current && !inCall.current && !ears.current?.hearing) void say(next.left_off.text, "happy");
    }
    return next;
  }, [add, say, showFlash, showTip]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>, stopped = false;
    const first = async () => {
      const s = await refresh(true).catch(() => null);
      if (!s || stopped) return;
      getSpeech().then((x) => { speech.current = x; }).catch(() => undefined);
      // A greeting once per part of the day, not at every page.
      const part = `${new Date().toDateString()}-${Math.floor(new Date().getHours() / 6)}`;
      if (s.settings.enabled && !s.settings.asleep && !s.left_off && s.greeting && store.get("cf-companion-greeted") !== part) {
        store.set("cf-companion-greeted", part);
        showTip(s.greeting, undefined, undefined, 12000);
        showFlash("happy", 3500);
      }
      if (s.settings.enabled && s.settings.wake_word && !s.settings.asleep && canEdit) void listen("name");
      // Loading the voice and the ears takes seconds the first time: before they are needed, so an answer comes at once.
      if (s.settings.enabled && !s.settings.asleep && canEdit) void getSpeech().then(async (x) => {
        if (s.settings.wake_word && x.ears.ready) await api("/companion/speech/ears", { method: "POST" });
        if (s.settings.voice && x.voice.ready) await apiRaw("/companion/speak", JSON.stringify({ text: HERE }), "application/json");
      }).catch(() => undefined);
    };
    const loop = async () => {
      if (stopped) return;
      if (settings.current?.enabled !== false) await refresh(false).catch(() => undefined);
      timer = setTimeout(loop, document.hidden ? 20000 : 6000);
    };
    void first().then(() => { timer = setTimeout(loop, 6000); });
    const changed = () => {
      const before = nameNow.current;
      void refresh(true).then((s) => {
        if (before && s.name !== before) { showFlash("happy", 3000); showTip(`I'm ${s.name} now. Write or say my name and I'll come.`); }
      }).catch(() => undefined);
      getSpeech().then((x) => { speech.current = x; }).catch(() => undefined); };
    window.addEventListener(COMPANION_CHANGED, changed);
    const undo = wakeSound();
    return () => {
      stopped = true;
      clearTimeout(timer);
      undo();
      window.removeEventListener(COMPANION_CHANGED, changed);
      ears.current?.stop();
      speaker.current?.stop();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Listening for the name follows its switch (which may be in Settings).
  const asleep = Boolean(state?.settings.asleep), wake = state?.settings.wake_word && !asleep, on = state?.settings.enabled && !asleep;
  const ready = Boolean(state);
  const firstWake = useRef(true);
  useEffect(() => {
    if (!ready) return;
    if (firstWake.current) { firstWake.current = false; return; } // the first look above did it
    if (wake && on && canEdit) { if (mode.current === "off") void listen("name"); }
    else if (mode.current === "name" || !on) { setMode("off"); ears.current?.stop(); }
  }, [wake, on, ready, canEdit, listen, setMode]);

  useEffect(() => { openNow.current = open; if (open) list.current?.scrollTo({ top: 1e6 }); }, [open, lines, busy, getting]);
  useEffect(() => { setTip(null); }, [pathname]);

  // ------------------------------------------------------------ moving it
  const drag = useRef<{ dx: number; dy: number; x: number; y: number; moved: boolean } | null>(null);
  function down(e: React.PointerEvent) {
    if (e.button !== 0 || !pos) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { dx: e.clientX - pos.x, dy: e.clientY - pos.y, x: e.clientX, y: e.clientY, moved: false };
  }
  function move(e: React.PointerEvent) {
    const d = drag.current;
    if (!d || (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 6)) return;
    d.moved = true;
    setDragging(true);
    setPos(fit({ x: e.clientX - d.dx, y: e.clientY - d.dy }));
  }
  function up(e: React.PointerEvent) {
    const d = drag.current;
    drag.current = null;
    setDragging(false);
    if (!d) return;
    if (!d.moved) { if (e.type !== "pointercancel") toggle(); return; }
    settle(fit({ x: e.clientX - d.dx, y: e.clientY - d.dy }));
  }
  function settle(p: { x: number; y: number }) {
    home.current = p;
    setPos(p);
    store.set("cf-companion-pos", JSON.stringify({ x: p.x / Math.max(1, window.innerWidth - size()), y: p.y / Math.max(1, window.innerHeight - size()) }));
  }
  async function toggleWake() {
    if (settings.current?.wake_word) return save({ wake_word: false });
    if (await listen("name")) { await save({ wake_word: true }); add("it", `I'm listening. Say “${nameNow.current}”.`); }
  }
  function toggle() {
    touched.current = Date.now();
    if (asleep && canEdit) void flip("back");
    setTip(null);
    if (!open) { void refresh(true).catch(() => undefined); setTimeout(() => input.current?.focus({ preventScroll: true }), 60); }
    setOpen(!open);
  }
  function keys(e: React.KeyboardEvent) {
    const by = { ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24] }[e.key];
    if (by && pos) { e.preventDefault(); settle(fit({ x: pos.x + by[0], y: pos.y + by[1] })); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); }
  }

  if (!state || !state.settings.enabled || !pos) return null;
  const SIZE = size();
  const who = state.settings.character, name = state.name;
  if (away) {
    return (
      <button type="button" onClick={() => { setAway(false); store.set("cf-companion-away", "0"); showFlash("happy", 2200); }} title={`Bring ${name} back`}
        className="cf-comp-tab fixed bottom-6 right-0 z-40 flex items-center gap-1.5 rounded-l-full border border-r-0 border-border bg-surface py-1 pl-1 pr-3 text-[12px] font-medium text-muted shadow-pop hover:text-text">
        <Character who={who} size={30} still />{name}
        {listening !== "off" && <span className="size-2 rounded-full bg-danger" title="Listening for its name" />}
      </button>
    );
  }

  const work = state.working.find((w) => !w.queued);
  if (call) {
    const felt = (feels || "") as Mood;
    return (
      <div className="cf-comp-root">
        <CallCard who={who} name={name} since={call.since} muted={muted} small={callSmall} you={said.you} it={getting ?? said.it} level={level}
          mood={speaking ? "talking" : busy ? "thinking" : hears && !muted ? "listening" : felt || (call.since && !muted ? "listening" : "idle")}
          status={!call.since ? (getting ? "One moment" : "Calling…") : muted ? "Your microphone is off" : speaking ? (state.settings.interrupt ? "Talking. You can cut in" : "Talking") : busy ? "Thinking…" : hears ? "Hearing you…" : "Listening. Go ahead"}
          onMute={mute} onEnd={() => void hangUp()} onSmall={() => setCallSmall(!callSmall)} onChat={() => { void hangUp(); setOpen(true); setTimeout(() => input.current?.focus({ preventScroll: true }), 80); }} />
      </div>
    );
  }
  const late = new Date().getHours() >= 23 || new Date().getHours() < 5;
  const mood: Mood = asleep ? "sleepy" : speaking ? "talking" : busy ? "thinking" : hears || listening === "talk" ? "listening" : flash ?? (work ? "working" : late && !open && Date.now() - touched.current > 180000 ? "sleepy" : "idle");

  // The panel opens towards the side with room.
  const w = Math.min(PANEL_W, view.w - 2 * EDGE), left = Math.min(Math.max(EDGE, pos.x + SIZE / 2 > view.w / 2 ? pos.x + SIZE - w : pos.x), view.w - w - EDGE);
  const above = pos.y + SIZE / 2 > view.h / 2;
  const room = above ? pos.y - EDGE - 6 : view.h - pos.y - SIZE - EDGE - 6;
  const side: React.CSSProperties = above ? { bottom: view.h - pos.y + 6 } : { top: pos.y + SIZE + 6 };
  const starters = state.tasks?.some((t) => t.text.startsWith("Give me")) ? ["What can you do?", "Best time to post on YouTube?"] : ["What are my tasks?", "What are you doing?", "Post them at the best time"];

  return (
    <div className="cf-comp-root">
      {open && (
        <section aria-label={`Talk with ${name}`} className="cf-comp cf-comp-panel fixed z-[45] flex flex-col overflow-hidden rounded-3xl border border-border bg-surface text-text shadow-pop"
          style={{ left, width: w, maxHeight: Math.max(220, Math.min(520, room)), ...side }}>
          <header className="flex items-center gap-1 border-b border-border py-2 pl-4 pr-2">
            {naming ? (
              <input autoFocus data-name="it" defaultValue={state.settings.name || name} maxLength={24} aria-label="Its name" placeholder={name}
                onFocus={(e) => e.target.select()} onBlur={(e) => void rename(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); else if (e.key === "Escape") { e.currentTarget.value = name; setNaming(false); } }}
                className="h-8 min-w-0 flex-1 rounded-full border border-primary/60 bg-bg px-3 text-[14px] font-semibold outline-none" />
            ) : <span className="min-w-0 flex-1 truncate text-[14px] font-semibold">{name}
              {canEdit && <button type="button" onClick={() => setNaming(true)} aria-label="Change its name" title="Give it your own name" className="ml-1 inline-grid size-6 place-items-center rounded-full align-middle text-faint hover:bg-surface-2 hover:text-text"><Pencil className="size-3" /></button>}
              <span className="ml-2 text-[12px] font-normal text-muted">{speaking ? "talking…" : busy ? "thinking…" : hears ? "hearing you…" : listening === "talk" ? "listening…" : asleep ? "switched off" : listening === "name" ? `say “${name}”` : work ? `${Math.round(work.progress * 100)}% done` : "online"}</span>
            </span>}
            {canEdit && <>
              <IconButton label={`Call ${name}`} onClick={() => void startCall()}><Phone /></IconButton>
              <IconButton on={alerts} label={alerts ? "Stop notifications on this computer" : "Notify me on this computer"} onClick={() => void toggleAlerts()}>{alerts ? <BellRing /> : <Bell />}</IconButton>
            </>}
            <IconButton label="Send away" onClick={() => { setOpen(false); setAway(true); store.set("cf-companion-away", "1"); speaker.current?.stop(); }}><Minus /></IconButton>
          </header>
          {canEdit && (
            <div role="group" aria-label={`${name}'s switches`} className="flex flex-wrap gap-1.5 border-b border-border px-3 py-2">
              <Chip on={state.settings.wake_word} label={state.settings.wake_word ? `Comes when you say “${name}”` : `Come when I say “${name}”`} onClick={() => void toggleWake()} icon={state.settings.wake_word ? <Ear /> : <EarOff />}>Hears its name</Chip>
              <Chip on={state.settings.voice} label={state.settings.voice ? "Voice on: press to mute" : "Speak aloud"} onClick={() => void toggleVoice()} icon={state.settings.voice ? <Volume2 /> : <VolumeX />}>Voice</Chip>
              <Chip label="Switch it off: no microphone, no voice. A tap brings it back" onClick={() => void flip("off")} icon={<Power />}>Switch off</Chip>
            </div>
          )}
          <div ref={list} className="min-h-0 flex-1 space-y-2 overflow-y-auto px-3 py-3 text-[13.5px] leading-relaxed" aria-live="polite">
            {state.greeting && <Bubble>{state.greeting}</Bubble>}
            {!lines.length && !!state.tasks?.length && (
              <Bubble>
                <span className="font-medium">Today</span>
                <ul className="mt-1 space-y-1">
                  {state.tasks.slice(0, 5).map((t, i) => (
                    <li key={i} className="flex gap-2"><span aria-hidden className={clsx("mt-[7px] size-1.5 shrink-0 rounded-full", t.who === "you" ? "bg-warning" : "bg-success")} />
                      <span>{t.href ? <Link href={t.href} className="hover:text-primary">{t.text}</Link> : t.text}<span className="text-muted">{t.who === "you" ? " (you)" : " (me)"}</span></span></li>
                  ))}
                </ul>
              </Bubble>
            )}
            {work && (
              <Bubble>
                I&apos;m {work.now} for “{work.title}”.{work.next && ` Next: ${work.next}.`}
                <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-border"><span className="block h-full rounded-full bg-primary transition-[width] duration-700" style={{ width: `${Math.max(3, work.progress * 100)}%` }} /></span>
              </Bubble>
            )}
            {lines.map((l) => (
              <Bubble key={l.id} mine={l.from === "you"}>
                <span className="whitespace-pre-wrap"><Text text={l.text} /></span>
                {!!l.links?.length && <span className="mt-1.5 flex flex-wrap gap-2">{l.links.map((k) => k.href.startsWith("/")
                  ? <Link key={k.href} href={k.href} className="font-medium text-primary hover:underline">{k.label}</Link>
                  : <a key={k.href} href={k.href} target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">{k.label}</a>)}</span>}
              </Bubble>
            ))}
            {busy && <Bubble><span className="cf-comp-dots" aria-label="Thinking"><i /><i /><i /></span></Bubble>}
            {getting && <Bubble><span className="text-muted">{getting}</span></Bubble>}
            {!lines.length && !busy && canEdit && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {starters.map((s) => <button key={s} type="button" onClick={() => void send(s)} className="rounded-full border border-border px-3 py-1 text-[12.5px] text-muted transition-colors hover:border-primary/50 hover:text-text">{s}</button>)}
              </div>
            )}
          </div>
          <form className="flex items-center gap-1.5 border-t border-border p-2" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
            {canEdit && <button type="button" onClick={() => void toggleMic()} aria-pressed={listening === "talk"} aria-label={listening === "talk" ? "Stop listening" : "Talk"} title={listening === "talk" ? "Stop listening" : "Talk"}
              className={clsx("grid size-9 shrink-0 place-items-center rounded-full transition-colors", listening === "talk" ? "bg-danger text-white" : "bg-surface-2 text-muted hover:text-text")}>
              {listening === "talk" ? <MicOff className="size-4" /> : <Mic className="size-4" />}
            </button>}
            <input ref={input} value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} aria-label={`Message to ${name}`} placeholder={listening === "talk" ? "I'm listening…" : "English, Hindi or Hinglish…"}
              className="h-9 min-w-0 flex-1 rounded-full border border-border bg-bg px-3.5 text-[13.5px] outline-none placeholder:text-faint focus:border-primary/60" />
            <button type="submit" disabled={!text.trim() || busy} aria-label="Send" className="grid size-9 shrink-0 place-items-center rounded-full bg-primary text-primary-fg transition-opacity disabled:opacity-40"><ArrowUp className="size-4" /></button>
          </form>
        </section>
      )}
      {!open && tip && !dragging && (
        <button type="button" onClick={toggle} className="cf-comp fixed z-[44] rounded-2xl border border-border bg-surface px-3.5 py-2.5 text-left text-[13px] leading-snug text-text shadow-pop"
          style={{ ...side, maxWidth: Math.min(270, view.w - 2 * EDGE), ...(pos.x + SIZE / 2 > view.w / 2 ? { right: Math.max(EDGE, view.w - pos.x - SIZE) } : { left: pos.x }) }}>
          <Text text={tip.text} />
        </button>
      )}
      <div role="button" tabIndex={0} aria-expanded={open} aria-label={asleep ? `${name} is switched off. Press Enter to switch it on.` : `${name}, your assistant. Press Enter to talk, arrow keys to move.`} title={open ? undefined : asleep ? `${name} is switched off: click to switch it on` : `${name}: click to talk, drag to move`}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={keys}
        className={clsx("cf-comp-me fixed z-[46] touch-none select-none rounded-full outline-none focus-visible:ring-2 focus-visible:ring-primary", dragging ? "cursor-grabbing" : "cf-comp-glide cursor-grab")}
        style={{ width: SIZE, height: SIZE, left: 0, top: 0, transform: `translate3d(${pos.x}px, ${pos.y}px, 0)` }}>
        <span className={clsx("block transition-[filter,opacity] duration-500", dragging && "cf-comp-held", asleep && !dragging && "opacity-60 grayscale")}><Character who={who} mood={dragging ? "happy" : mood} size={SIZE} level={level} /></span>
        {listening !== "off" && <span className="absolute right-1 top-1 grid size-5 place-items-center rounded-full bg-danger text-white shadow" title={listening === "name" ? `Listening for “${name}”. Only on this computer.` : "Listening"}><Mic className="size-3" /></span>}
      </div>
    </div>
  );
}

function IconButton({ on, label, onClick, children }: { on?: boolean; label: string; onClick: () => void; children: React.ReactElement }) {
  return <button type="button" onClick={onClick} aria-label={label} title={label} aria-pressed={on} className={clsx("grid size-8 place-items-center rounded-full transition-colors hover:bg-surface-2 [&>svg]:size-4", on ? "text-primary" : "text-muted hover:text-text")}>{children}</button>;
}

/** 0.8.6: one of its switches, in its own window. */
function Chip({ on, label, onClick, icon, children }: { on?: boolean; label: string; onClick: () => void; icon: React.ReactElement; children: React.ReactNode }) {
  return <button type="button" onClick={onClick} aria-label={label} title={label} aria-pressed={on} className={clsx("inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[12px] font-medium transition-colors [&>svg]:size-3.5", on ? "border-primary/50 bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{icon}{children}</button>;
}

function Bubble({ mine, children }: { mine?: boolean; children: React.ReactNode }) {
  return <div className={clsx("w-fit max-w-[88%] break-words rounded-2xl px-3 py-2", mine ? "ml-auto rounded-br-md bg-primary text-primary-fg" : "rounded-bl-md bg-surface-2")}>{children}</div>;
}
