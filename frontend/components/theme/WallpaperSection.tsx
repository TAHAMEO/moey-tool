"use client";

import clsx from "clsx";
import { Check, ImagePlus, Loader2, Lock, X } from "lucide-react";
import { useRef, useState } from "react";
import { Card } from "@/components/ui";
import { useWallpapers, type Appearance } from "@/lib/appearance";

/** "Your picture" on the Customize theme page: add pictures, pick one as the background, soften it. */
export function WallpaperSection({ appearance: a, update }: { appearance: Appearance; update: (change: Partial<Appearance> | null) => void }) {
  const { list, add, remove, max } = useWallpapers();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const using = a.visual === "photo" ? list.find((w) => w.id === a.photo.id) : undefined;

  const onFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    let last: string | null = null;
    for (const file of Array.from(files).slice(0, max)) {
      try {
        last = (await add(file)).id;
      } catch (e) {
        setError(e instanceof Error ? e.message : "Couldn't add that picture.");
        break;
      }
    }
    if (last) update({ visual: "photo", photo: { ...a.photo, id: last } });
    setBusy(false);
    if (input.current) input.current.value = "";
  };

  const drop = (id: string) => {
    remove(id);
    if (a.visual === "photo" && a.photo.id === id) update({ visual: "clipforge", photo: { ...a.photo, id: null } });
  };

  return (
    <Card className="p-5">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        <button type="button" onClick={() => input.current?.click()} disabled={busy || list.length >= max}
          className="press group flex aspect-[16/10] flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-border text-muted transition-colors hover:border-primary/50 hover:text-primary disabled:opacity-50">
          {busy ? <Loader2 className="size-6 animate-spin" aria-hidden /> : <ImagePlus className="size-6 transition-transform duration-500 ease-[var(--ease-spring)] group-hover:scale-110" aria-hidden />}
          <span className="text-[13px] font-semibold">{busy ? "Adding…" : "Add your picture"}</span>
          <span className="text-[11.5px] text-faint">{list.length >= max ? `${max} at most` : "JPG, PNG or WebP"}</span>
        </button>
        <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={(e) => onFiles(e.target.files)} />

        {list.map((w) => {
          const on = using?.id === w.id;
          return (
            <div key={w.id} className="group relative">
              <button type="button" aria-pressed={on} aria-label="Use this picture as the background"
                onClick={() => update({ visual: "photo", photo: { ...a.photo, id: w.id } })}
                className={clsx("block aspect-[16/10] w-full overflow-hidden rounded-xl transition-[transform,box-shadow] duration-500 ease-[var(--ease-apple)] hover:-translate-y-0.5",
                  on ? "shadow-[0_0_0_2px_var(--surface),0_0_0_4px_var(--primary)]" : "shadow-sm")}>
                {/* A data URL saved in this browser: next/image can't take it. */}
                <img src={w.src} alt="" loading="lazy" decoding="async" className="size-full object-cover transition-transform duration-700 ease-[var(--ease-apple)] group-hover:scale-105" />
              </button>
              <span className="pointer-events-none absolute bottom-2 left-2 size-4 rounded-full border-2 border-white shadow" style={{ background: w.accent }}
                title="The colour taken from this picture" aria-hidden />
              {on && (
                <span className="pointer-events-none absolute right-2 top-2 grid size-6 place-items-center rounded-full bg-primary text-white shadow" aria-hidden>
                  <Check className="size-3.5" strokeWidth={3} />
                </span>
              )}
              <button type="button" onClick={() => drop(w.id)} aria-label="Remove this picture"
                className="absolute left-2 top-2 grid size-6 place-items-center rounded-full bg-black/55 text-white opacity-0 backdrop-blur transition-opacity hover:bg-black/75 focus:opacity-100 group-hover:opacity-100">
                <X className="size-3.5" />
              </button>
            </div>
          );
        })}
      </div>

      {error && <p className="mt-3 text-[13px] font-medium text-danger" role="alert">{error}</p>}

      <div className={clsx("mt-5 grid gap-5 sm:grid-cols-2", !using && "pointer-events-none opacity-50")} aria-disabled={!using}>
        <Slider label="Blur" value={a.photo.blur} max={30} unit="px" disabled={!using}
          onChange={(blur) => update({ photo: { ...a.photo, blur } })} />
        <Slider label="Fade" value={a.photo.dim} max={80} unit="%" disabled={!using}
          onChange={(dim) => update({ photo: { ...a.photo, dim } })} />
      </div>

      <p className="mt-4 flex items-start gap-2 text-[12.5px] text-faint">
        <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        Your pictures stay in this browser on this computer; they are never uploaded. Buttons and links take a colour from the picture you choose.
      </p>
    </Card>
  );
}

function Slider({ label, value, max, unit, disabled, onChange }: {
  label: string; value: number; max: number; unit: string; disabled: boolean; onChange: (v: number) => void;
}) {
  return (
    <label className="block">
      <span className="flex items-center justify-between text-[13px] font-medium text-text">
        {label} <span className="tabular-nums text-muted">{value}{unit}</span>
      </span>
      <input type="range" min={0} max={max} value={Math.min(value, max)} disabled={disabled} className="mt-2 w-full accent-[var(--primary)]"
        onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}
