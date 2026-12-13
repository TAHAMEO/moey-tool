"use client";

import { Camera, Pencil, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Field, Input, Modal } from "@/components/ui";
import type { Me } from "@/lib/types";

/**
 * The person's own name and picture in the sidebar. Anyone can set them for themselves; they are kept in this
 * browser (per signed-in account), so nothing on the server changes. The founders on the About page are fixed.
 */
type Profile = { name?: string; photo?: string };

const EVENT = "cf-profile";
const MAX_NAME = 40;
const PHOTO_SIZE = 256;

function key(me: Me) {
  return `cf-profile:${me.id}`;
}

function read(me: Me): Profile {
  try {
    const raw = localStorage.getItem(key(me));
    return raw ? (JSON.parse(raw) as Profile) : {};
  } catch {
    return {};
  }
}

/** The name and picture to show for this account: the person's own choice, else the account's name. */
export function useProfile(me: Me) {
  const [profile, setProfile] = useState<Profile>({});
  useEffect(() => {
    setProfile(read(me));
    const onChange = () => setProfile(read(me));
    window.addEventListener(EVENT, onChange);
    window.addEventListener("storage", onChange);
    return () => {
      window.removeEventListener(EVENT, onChange);
      window.removeEventListener("storage", onChange);
    };
  }, [me]);

  const save = useCallback((next: Profile) => {
    localStorage.setItem(key(me), JSON.stringify(next)); // throws when storage is full or off: the caller says so
    window.dispatchEvent(new Event(EVENT));
  }, [me]);

  const fallback = me.display_name || me.email.replace(/@.*/, "");
  return { name: profile.name?.trim() || fallback, photo: profile.photo, profile, save, fallback };
}

/** "Abdul Ahad" → "AA", "taha.amin@…" → "TA" (whole characters, so an emoji or accented letter stays intact). */
export function initials(name: string): string {
  const words = name.replace(/@.*/, "").split(/[\s._-]+/).filter(Boolean);
  const first = (word: string) => Array.from(word)[0] ?? "";
  return (first(words[0] ?? "") + (words.length > 1 ? first(words[words.length - 1]) : "")).toUpperCase() || "?";
}

export function Avatar({ name, photo, className = "size-9 text-[12px]" }: { name: string; photo?: string; className?: string }) {
  return photo ? (
    // eslint-disable-next-line @next/next/no-img-element -- a small data: URL made in this browser
    <img src={photo} alt="" className={`${className} shrink-0 rounded-full object-cover ring-1 ring-white/15`} />
  ) : (
    <span className={`${className} flex shrink-0 items-center justify-center rounded-full bg-brand font-semibold text-white`} aria-hidden>
      {initials(name)}
    </span>
  );
}

/** Squares and shrinks a picture to 256 × 256 so it stays small in the browser's storage. */
function toAvatar(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const side = Math.min(img.naturalWidth, img.naturalHeight);
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = PHOTO_SIZE;
      const ctx = canvas.getContext("2d");
      if (!ctx || !side) {
        URL.revokeObjectURL(url);
        reject(new Error("This picture can't be read."));
        return;
      }
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, PHOTO_SIZE, PHOTO_SIZE);
      URL.revokeObjectURL(url);
      resolve(canvas.toDataURL("image/jpeg", 0.86));
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("This picture can't be read. Try a JPG or PNG."));
    };
    img.src = url;
  });
}

/** The sidebar's name and picture; click to change them. */
export function ProfileButton({ me }: { me: Me }) {
  const { name, photo, profile, save, fallback } = useProfile(me);
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} aria-label={`Your profile: ${name}. Change your name or picture`}
        className="group flex min-w-0 flex-1 items-center gap-2.5 rounded-xl p-0.5 text-left transition-colors hover:bg-white/[0.04]">
        <span className="relative">
          <Avatar name={name} photo={photo} />
          <span className="absolute -bottom-0.5 -right-0.5 flex size-4 items-center justify-center rounded-full bg-surface text-muted opacity-0 ring-1 ring-border transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden>
            <Pencil className="size-2.5" />
          </span>
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] font-medium text-text">{name}</span>
          <span className="block text-[11px] text-faint">Edit profile</span>
        </span>
      </button>
      {open && <ProfileDialog profile={profile} fallback={fallback} save={save} onClose={() => setOpen(false)} />}
    </>
  );
}

function ProfileDialog({ profile, fallback, save, onClose }: {
  profile: Profile; fallback: string; save: (next: Profile) => void; onClose: () => void;
}) {
  const toast = useToast();
  const [name, setName] = useState(profile.name ?? "");
  const [photo, setPhoto] = useState(profile.photo);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const shown = name.trim() || fallback;

  async function pick(file: File | undefined) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      toast("error", "Choose a picture (JPG, PNG, WebP…).");
      return;
    }
    if (file.size > 15 * 1024 * 1024) {
      toast("error", "That picture is over 15 MB. Choose a smaller one.");
      return;
    }
    setBusy(true);
    try {
      setPhoto(await toAvatar(file));
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "This picture can't be read.");
    } finally {
      setBusy(false);
    }
  }

  function submit() {
    try {
      const before = profile;
      save({ name: name.trim().slice(0, MAX_NAME) || undefined, photo });
      toast("success", "Profile saved.", { undo: () => save(before) });
      onClose();
    } catch {
      toast("error", "Couldn't save your profile in this browser (its storage is full or switched off).");
    }
  }

  return (
    <Modal open onClose={onClose} title="Your profile"
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={busy}>Save</Button></>}>
      <div className="flex flex-col items-center gap-3 pb-2">
        <button type="button" onClick={() => fileRef.current?.click()} className="group relative rounded-full" aria-label="Choose a picture">
          <Avatar name={shown} photo={photo} className="size-24 text-[28px]" />
          <span className="absolute inset-0 flex items-center justify-center rounded-full bg-black/45 text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
            <Camera className="size-6" aria-hidden />
          </span>
        </button>
        <input ref={fileRef} type="file" accept="image/*" className="hidden"
          onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        <div className="flex gap-2">
          <Button size="sm" variant="secondary" icon={<Camera className="size-3.5" />} onClick={() => fileRef.current?.click()}>
            {photo ? "Change picture" : "Add a picture"}
          </Button>
          {photo && (
            <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} onClick={() => setPhoto(undefined)}>Remove</Button>
          )}
        </div>
      </div>
      <Field label="Your name" hint={`shown in the sidebar · up to ${MAX_NAME} characters`}>
        <Input value={name} maxLength={MAX_NAME} placeholder={fallback} autoComplete="name"
          onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} />
      </Field>
      <p className="mt-3 text-[12px] text-faint">Kept in this browser only. The founders on the About page don&apos;t change.</p>
    </Modal>
  );
}
