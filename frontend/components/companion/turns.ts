/** When somebody has finished speaking (0.8.8).
 *
 *  A fixed wait is wrong both ways: short, it cuts people off in the middle of a thought; long, every answer comes late.
 *  So what was said so far is written down already at the first short silence. After a whole sentence the answer starts
 *  right away; after "and …" it waits for the rest; and whoever goes on talking is simply listened to. */

export type Heard = { called: boolean; text: string; shown: string; language: string; ends: boolean; turn: "yes" | "maybe" | "no"; power?: string };
export type Pace = "quick" | "normal" | "patient";

/** A silence this long is worth a first look (seconds). */
export const LOOK = 0.21;
/** How many answers begin: made while the call is picked up, so the voice is there at once. */
export const OPENERS = { en: ["Yes.", "No.", "Okay."], hi: ["हाँ!", "हाँ।", "नहीं।", "ठीक है।"] };
/** The silence that ends a turn, by what the words say: a whole sentence, not clear, in the middle of one, nothing said. */
const WAIT = { yes: 0.42, maybe: 0.72, no: 1.5, empty: 0.7 };
const PACE: Record<Pace, number> = { quick: 0.85, normal: 1, patient: 1.7 };

export type Draft = { result?: Heard; failed?: boolean };

/** How long the silence has to be now. `usual`: without a first look (it failed, or this is not a talk). */
export function patience(draft: Draft | null, usual: number, pace: Pace, slower = 1): number {
  const by = PACE[pace] * slower;
  if (!draft || draft.failed) return usual * by;
  if (!draft.result) return Math.max(3, usual * by); // still working it out; without its words there is nothing to answer yet
  const { text, turn } = draft.result;
  return (text ? WAIT[turn] ?? WAIT.maybe : WAIT.empty) * by;
}

const LINKS = /\s(?=(?:and|but|because|so|which|then|when|or|और|लेकिन|क्योंकि|तो|फिर|जब|या|पर)\s)/u;

/** Cuts a long piece where a speaker would take a breath: at a comma, else before "and", "because", "और". */
function breath(s: string, from: number, to: number): [string, string] | null {
  const comma = s.slice(from, to).search(/[,;:،–—]\s/);
  if (comma >= 0) return [s.slice(0, from + comma + 1), s.slice(from + comma + 1)];
  const link = s.slice(from + 8, to + 10).search(LINKS);
  if (link >= 0 && s.length - (from + 8 + link) > 12) return [`${s.slice(0, from + 8 + link)},`, s.slice(from + 8 + link)];
  const later = s.slice(from, to + 36).search(/[,;:،–—]\s|(?<=[\u0900-\u097f](?:कर|करके|लिए))\s/u); // "…चुनकर | शॉर्ट्स बनाता हूँ"
  return later >= 0 && s.length - (from + later) > 12 ? [s.slice(0, from + later + 1), s.slice(from + later + 1)] : null;
}

/** What is said in one breath each. The first is short, so the voice starts soon; the second not long, so it is ready in time. */
export function pieces(text: string): string[] {
  const out: string[] = [];
  for (const s of text.match(/[^.!?।؟۔…]+[.!?।؟۔…]*["”’]?\s*/g) ?? [text]) {
    if (out.length > 1 && out[out.length - 1].length + s.length < 90) out[out.length - 1] += s;
    else out.push(s);
  }
  // "Yes." is ready beforehand (OPENERS) and over soon, so what follows it has to be short as well.
  const at = out.length > 1 && out[0].trim().length < 12 ? 1 : 0;
  if (out[at].trim().length > 42) {
    const cut = breath(out[at], 10, 52);
    if (cut) out.splice(at, 1, ...cut);
  }
  if (out[at + 1]?.trim().length > 110) {
    const cut = breath(out[at + 1], 30, 100);
    if (cut) out.splice(at + 1, 1, ...cut);
  }
  return out.map((s) => s.trim()).filter((s) => /[\p{L}\p{N}]/u.test(s)).slice(0, 16);
}

const GOES_ON = /^\W*(on|in|for|with|and|or|to|at|from|of|without|because|so|that|if|by|into|after|before|under|every|पर|में|से|को|के|की|का|और|या|तो|तक|लिए|par|mein|se|ko|ke|ki|ka|aur|ya|to|tak|liye)(?![\p{L}\p{M}])/iu;

/** "How do I put my logo" … "on every video": the second half of a sentence that was answered too soon. */
export function together(before: string, now: string): string {
  return before && GOES_ON.test(now) ? `${before.replace(/[\s.?!।؟…]+$/u, "")} ${now}` : now;
}
