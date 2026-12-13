"use client";

import { Search, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { SETTINGS_SECTIONS } from "@/lib/nav";

/**
 * Search in Settings (0.8): typing hides every setting that doesn't mention all the words and marks
 * the words in the ones left. It works on the page as shown (each section's rows, and inside a row its
 * switches and number fields), so a new setting is found without being listed anywhere. Words in a
 * section's name or keywords (lib/nav.ts) keep the whole section.
 */
const HIDDEN = "data-search-hidden";
const MARK = "cf-search";
/** What makes a part of a row a setting of its own. */
const CONTROL = "label, [data-setting], [role='group'], [role='switch'], input, select, textarea";
/** Marks at most this many places (a one-letter search would mark the whole page). */
const MAX_MARKS = 400;

export type Found = { sections: string[]; rows: number };

function wordsOf(query: string): string[] {
  return query.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 8);
}

function mentions(text: string, words: string[]): boolean {
  return words.every((word) => text.includes(word));
}

function textOf(element: Element): string {
  return (element.textContent ?? "").toLowerCase();
}

/** Shows only what mentions every word of `query` under `root` (all of it for an empty query). */
export function filterSettings(root: HTMLElement, query: string): Found {
  const words = wordsOf(query);
  const found: Found = { sections: [], rows: 0 };
  for (const section of Array.from(root.querySelectorAll<HTMLElement>("section[id]"))) {
    if (section.parentElement?.closest("section[id]")) continue;
    if (!words.length) {
      section.removeAttribute(HIDDEN);
      section.querySelectorAll(`[${HIDDEN}]`).forEach((el) => el.removeAttribute(HIDDEN));
      found.sections.push(section.id);
      continue;
    }
    const meta = SETTINGS_SECTIONS.find((s) => s.id === section.id);
    const head = section.firstElementChild;
    const card = section.children[1];
    const whole = mentions(`${meta?.label ?? ""} ${meta?.keywords ?? ""} ${head ? textOf(head) : ""}`.toLowerCase(), words);
    let shown = 0;
    for (const row of Array.from(card?.children ?? [])) {
      const match = whole || mentions(textOf(row), words);
      row.toggleAttribute(HIDDEN, !match);
      if (!match) continue;
      shown += 1;
      // A row of several settings: only the ones that mention the words, when one does (else the row's
      // own text matched, and all of it stays). A setting is a part of the row with a control in it; text
      // around them (a heading, a note) stays.
      const parts = Array.from(row.children);
      parts.forEach((part) => part.removeAttribute(HIDDEN));
      const items = parts.filter((part) => part.matches(CONTROL) || part.querySelector(CONTROL) !== null);
      const hits = whole ? [] : items.filter((item) => mentions(textOf(item), words));
      for (const item of items) item.toggleAttribute(HIDDEN, hits.length > 0 && !hits.includes(item));
    }
    section.toggleAttribute(HIDDEN, shown === 0);
    if (shown) found.sections.push(section.id);
    found.rows += shown;
  }
  mark(root, words);
  return found;
}

/** Marks the words in what is shown (CSS highlights: the page itself isn't changed). */
function mark(root: HTMLElement, words: string[]) {
  if (typeof CSS === "undefined" || !("highlights" in CSS) || typeof Highlight === "undefined") return;
  if (!words.length) {
    CSS.highlights.delete(MARK);
    return;
  }
  const ranges: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node && ranges.length < MAX_MARKS; node = walker.nextNode()) {
    const value = node.nodeValue ?? "";
    const text = value.toLowerCase();
    if (!text.trim() || text.length !== value.length || node.parentElement?.closest(`[${HIDDEN}]`)) continue;
    for (const word of words) {
      for (let at = text.indexOf(word); at >= 0 && ranges.length < MAX_MARKS; at = text.indexOf(word, at + word.length)) {
        const range = new Range();
        range.setStart(node, at);
        range.setEnd(node, at + word.length);
        ranges.push(range);
      }
    }
  }
  CSS.highlights.set(MARK, new Highlight(...ranges));
}

/** Runs the search on `root` whenever the query or the page under it changes. */
export function useSettingsSearch(root: RefObject<HTMLElement | null>, query: string, ready: unknown): Found | null {
  const [found, setFound] = useState<Found | null>(null);
  useLayoutEffect(() => {
    const element = root.current;
    if (!element) return;
    let frame = 0;
    let last = "";
    const run = () => {
      frame = 0;
      const result = filterSettings(element, query);
      const key = query.trim() ? `${result.rows}|${result.sections.join(",")}` : "";
      if (key !== last) {
        last = key;
        setFound(query.trim() ? result : null);
      }
    };
    run();
    if (!query.trim()) return;
    // Sections that load their own lists (accounts, backups) arrive later: search those too.
    const observer = new MutationObserver(() => {
      if (!frame) frame = requestAnimationFrame(run);
    });
    observer.observe(element, { childList: true, subtree: true });
    return () => {
      observer.disconnect();
      if (frame) cancelAnimationFrame(frame);
    };
  }, [root, query, ready]);
  useEffect(() => () => {
    if (typeof CSS !== "undefined" && "highlights" in CSS) CSS.highlights.delete(MARK);
  }, []);
  return found;
}

/** The command bar's "Search Settings for …" (?q=): taken once, then taken off the address. */
export function QueryFromUrl({ onQuery }: { onQuery: (query: string) => void }) {
  const params = useSearchParams();
  const q = params.get("q");
  const latest = useRef(onQuery);
  latest.current = onQuery;
  useEffect(() => {
    if (q === null) return;
    latest.current(q.slice(0, 100));
    window.history.replaceState(window.history.state, "", `/settings${window.location.hash}`);
  }, [q]);
  return null;
}

export function SearchField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <div className="relative w-full sm:w-72">
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" aria-hidden />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder="Search settings"
        aria-label="Search settings" autoComplete="off" spellCheck={false}
        onKeyDown={(e) => { if (e.key === "Escape" && value) { e.preventDefault(); onChange(""); } }}
        className="h-10 w-full rounded-xl border border-border bg-surface pl-9 pr-9 text-sm text-text shadow-xs transition-[border-color,box-shadow] placeholder:text-faint hover:border-faint/50 focus:border-primary/60 focus:outline-none focus:ring-4 focus:ring-primary/15 [&::-webkit-search-cancel-button]:hidden" />
      {value && (
        <button type="button" onClick={() => onChange("")} aria-label="Clear the search"
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-faint transition-colors hover:bg-surface-2 hover:text-text">
          <X className="size-3.5" />
        </button>
      )}
    </div>
  );
}
