"use client";

import clsx from "clsx";
import { ArrowUp, Film, HardDrive, LayoutTemplate, Link2, MessageSquarePlus, Paperclip, PlayCircle, Radio, Scissors, Sparkles, Wand2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BrandMark } from "@/components/brand";
import { GuideCard, useGuide } from "@/components/GettingStarted";
import { MessageView } from "@/components/chat/MessageView";
import { browserZone } from "@/components/schedule";
import { useToast } from "@/components/toast";
import { Button, ErrorState, ProgressBar, Spinner } from "@/components/ui";
import { api, formatBytes, platformName, timeAgo, uploadMedia } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Conversation, Guide, Message, TemplateCatalog } from "@/lib/types";

// Extensions too: Windows doesn't map every video type (.mkv, for one) to video/*, so the picker would hide them.
const MEDIA_ACCEPT = "video/*,audio/*,.mp4,.mov,.m4v,.webm,.mkv,.avi,.mp3,.m4a,.wav,.aac,.flac,.ogg,.png,.jpg,.jpeg,.webp,.ttf,.otf,.woff,.zip";
// 0.8.6: a photo gets words written on it, a font joins the caption fonts
const PICTURE = /\.(png|jpe?g|webp)$/i, FONT = /\.(ttf|otf|woff|zip)$/i;

const SUGGESTIONS = [
  { icon: PlayCircle, text: "Create 5 Shorts from this YouTube video: " },
  { icon: Film, text: "Process this Instagram Reel: " },
  { icon: Radio, text: "Watch this livestream and create clips: " },
  { icon: Sparkles, text: "What have you learned about my best clips?" },
  { icon: Wand2, text: "How can I improve my latest clips?" },
  { icon: Scissors, text: "Make clip 1 3 seconds shorter and use karaoke captions" },
];

function detectLinks(text: string): { platform: string; url: string }[] {
  const urls = text.match(/(https?:\/\/[^\s]+|(?:www\.)?(?:youtube\.com|youtu\.be|instagram\.com|drive\.google\.com)\/[^\s]+)/gi) ?? [];
  return urls.slice(0, 5).map((url) => {
    const u = url.toLowerCase();
    const platform = /youtu\.?be/.test(u) ? (/\/live\//.test(u) ? "YouTube livestream" : /\/shorts\//.test(u) ? "YouTube Short" : "YouTube video")
      : /instagram\.com/.test(u) ? (/\/p\//.test(u) ? "Instagram post" : "Instagram Reel")
      : /drive\.google\.com/.test(u) ? "Google Drive file" : "Direct link";
    return { platform, url };
  });
}

export default function BrainChatPage() {
  const toast = useToast();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [upload, setUpload] = useState<{ name: string; size: number; progress: number; assetId?: string } | null>(null);
  const uploadAbort = useRef<AbortController | null>(null);
  const { data: templates } = useResource<TemplateCatalog>("/settings/templates");
  const { data: place } = useResource<{ managed: boolean; ok?: boolean; path?: string; default?: boolean; free_gb: number | null; low?: boolean; message?: string }>(
    "/storage/summary", { poll: 60000 });
  const [template, setTemplate] = useState(""); // for the next message; "" = as in Settings
  const [showList, setShowList] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const { guide, setHidden } = useGuide();

  const loadConversations = useCallback(async () => {
    const list = await api<Conversation[]>("/chat/conversations");
    setConversations(list);
    setConversationsError(null);
    return list;
  }, []);

  // Opens the latest conversation. A failure shows in the list with a retry; a new chat still works meanwhile.
  const openLatest = useCallback(async () => {
    try {
      const list = await loadConversations();
      if (list.length) setActive((current) => current ?? list[0].id);
    } catch (err) {
      setConversationsError(err instanceof Error ? err.message : "Could not load your conversations");
    }
  }, [loadConversations]);

  useEffect(() => {
    openLatest();
  }, [openLatest]);

  const loadMessages = useCallback(async (conversationId: string) => {
    setLoadingMessages(true);
    setMessagesError(null);
    try {
      setMessages(await api<Message[]>(`/chat/conversations/${conversationId}/messages`));
    } catch (err) {
      setMessages([]);
      setMessagesError(err instanceof Error ? err.message : "Could not load this conversation");
    } finally {
      setLoadingMessages(false);
    }
  }, []);

  useEffect(() => {
    if (!active) {
      setMessages([]);
      setMessagesError(null);
      return;
    }
    loadMessages(active);
  }, [active, loadMessages]);

  useEffect(() => {
    // An empty chat opens at the top of the welcome (on a phone it is taller than the screen).
    if (!messages.length && !sending) scrollRef.current?.scrollTo({ top: 0 });
    else bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  // A card that grows (the time bar appears once the plan is known) stays in view, unless the owner scrolled up.
  useEffect(() => {
    const box = scrollRef.current, content = box?.firstElementChild;
    if (!box || !content || !messages.length) return;
    let last = content.scrollHeight;
    const observer = new ResizeObserver(() => {
      const grown = content.scrollHeight - last;
      last = content.scrollHeight;
      const below = box.scrollHeight - box.scrollTop - box.clientHeight;
      if (grown > 0 && below - grown < 120) box.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
    });
    observer.observe(content);
    return () => observer.disconnect();
  }, [messages.length]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(200, el.scrollHeight)}px`;
  }, [text]);

  const links = useMemo(() => detectLinks(text), [text]);

  async function ensureConversation(): Promise<string> {
    if (active) return active;
    const created = await api<Conversation>("/chat/conversations", { body: {} });
    setConversations((c) => [created, ...c]);
    setActive(created.id);
    return created.id;
  }

  async function send(event?: React.FormEvent) {
    event?.preventDefault();
    const content = text.trim();
    if ((!content && !upload?.assetId) || sending) return;
    setSending(true);
    const optimistic: Message = { id: `tmp-${Date.now()}`, role: "user", content: content || "(uploaded a file)",
      meta: { attachments: upload?.assetId ? [upload.assetId] : [] } };
    setMessages((m) => [...m, optimistic]);
    setText("");
    const attachments = upload?.assetId ? [upload.assetId] : [];
    setUpload(null);
    try {
      const conversationId = await ensureConversation();
      const reply = await api<Message>(`/chat/conversations/${conversationId}/messages`,
        { body: { text: content, attachments, timezone: browserZone(), template: template || null } });
      setMessages((m) => [...m, reply]);
      if (reply.meta?.renamed) window.dispatchEvent(new CustomEvent("cf-companion-changed"));
      loadConversations().catch(() => undefined);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Message failed");
      setMessages((m) => m.filter((msg) => msg.id !== optimistic.id));
      setText(content);
    } finally {
      setSending(false);
      inputRef.current?.focus();
    }
  }

  async function onFile(file: File) {
    uploadAbort.current?.abort();
    const controller = new AbortController();
    uploadAbort.current = controller;
    setUpload({ name: file.name, size: file.size, progress: 0 });
    try {
      // Sent in pieces of a few MB: a single big request is cut off at 10 MB by the Windows app's web server.
      const result = await uploadMedia(file, (p) => setUpload((u) => (u && !u.assetId ? { ...u, progress: p } : u)),
        controller.signal);
      if (controller.signal.aborted) return;
      setUpload({ name: file.name, size: file.size, progress: 1, assetId: result.asset_id });
      if (!text.trim() && FONT.test(file.name)) setText("Use this font for my captions");
      else if (!text.trim() && !PICTURE.test(file.name)) setText("Create the best Shorts from this upload");
    } catch (err) {
      if (controller.signal.aborted) return;
      setUpload(null);
      toast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      if (uploadAbort.current === controller) uploadAbort.current = null;
    }
  }

  function removeUpload() {
    uploadAbort.current?.abort();
    uploadAbort.current = null;
    setUpload(null);
  }

  const empty = !loadingMessages && !messagesError && messages.length === 0;
  // On Brain Chat the first step happens right here: its button puts the cursor in the box instead of reloading the page.
  const guideHere: Guide | null = guide && {
    ...guide, steps: guide.steps.map((s) => (s.action?.href === "/" ? { ...s, action: { ...s.action, label: "Paste it below" } } : s)),
  };

  return (
    <div className="flex h-[calc(100dvh-3.5rem)] lg:h-dvh">
      <aside className={clsx("absolute z-20 h-full w-72 shrink-0 flex-col border-r border-border bg-surface shadow-pop md:static md:flex md:bg-surface/60 md:shadow-none md:backdrop-blur-xl",
        showList ? "flex" : "hidden")}>
        <div className="flex items-center justify-between px-4 py-4">
          <span className="text-[13px] font-semibold text-text">Conversations</span>
          <Button size="sm" variant="secondary" icon={<MessageSquarePlus className="size-4" />}
            onClick={() => { setActive(null); setMessages([]); setShowList(false); inputRef.current?.focus(); }}>
            New
          </Button>
        </div>
        <div className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-4">
          {conversations.map((c) => (
            <button key={c.id} onClick={() => { setActive(c.id); setShowList(false); }}
              className={clsx("relative block w-full truncate rounded-xl px-3 py-2 text-left text-[13px] transition-colors",
                c.id === active ? "bg-primary-soft font-medium text-text" : "text-muted hover:bg-surface-2 hover:text-text")}>
              {c.id === active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-brand" aria-hidden />}
              <span className="block truncate">{c.title}</span>
              <span className="text-[11px] text-faint">{timeAgo(c.updated_at)}</span>
            </button>
          ))}
          {!conversations.length && (conversationsError
            ? <ErrorState compact title="Couldn't load your conversations" message={conversationsError} onRetry={openLatest} />
            : <p className="px-3 text-[13px] text-faint">No conversations yet.</p>)}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-border bg-surface/60 px-4 py-2.5 backdrop-blur md:hidden">
          <Button size="sm" variant="secondary" onClick={() => setShowList(!showList)}>Conversations</Button>
        </div>
        <div ref={scrollRef} className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-6 px-4 py-6 sm:px-6">
            {loadingMessages && <div className="flex justify-center py-10"><Spinner className="size-5" /></div>}
            {messagesError && !loadingMessages && active && (
              <ErrorState title="Couldn't load this conversation" message={messagesError} onRetry={() => loadMessages(active)} />
            )}
            {empty && (
              <div className="animate-fade-up py-8 text-center sm:py-14">
                <div className="relative mx-auto mb-7 size-14">
                  <div className="animate-halo absolute -inset-3 rounded-[28px] bg-brand blur-xl" aria-hidden />
                  <BrandMark className="relative size-14 rounded-2xl" />
                </div>
                <h1 className="text-[28px] font-semibold tracking-[-0.02em] sm:text-[34px]">
                  What should we make <span className="text-gradient">today?</span>
                </h1>
                <p className="mx-auto mt-3 max-w-lg text-[15px] leading-relaxed text-muted">
                  Paste a link and tell me what you want. I check what access is available, find the strongest moments, edit
                  captioned clips and prepare them for YouTube and Instagram.
                </p>
                {guideHere && !guideHere.hidden && (
                  <GuideCard guide={guideHere} className="mx-auto mt-8 max-w-2xl"
                    onHide={() => setHidden(true).catch((err) => toast("error", err instanceof Error ? err.message : "Could not hide it"))}
                    onAction={(href) => {
                      if (href !== "/") return false;
                      inputRef.current?.focus();
                      return true;
                    }} />
                )}
                <div className="mx-auto mt-8 grid max-w-2xl gap-2.5 sm:grid-cols-2">
                  {SUGGESTIONS.map(({ icon: Icon, text: s }) => (
                    <button key={s} onClick={() => { setText(s); inputRef.current?.focus(); }}
                      className="group flex items-center gap-3 rounded-2xl border border-border bg-surface/80 p-2.5 text-left sm:p-3 text-[13px] text-muted shadow-card backdrop-blur transition-[border-color,box-shadow,color,transform] duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:text-text hover:shadow-pop">
                      <span className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary transition-colors group-hover:bg-brand group-hover:text-white sm:size-9">
                        <Icon className="size-4" />
                      </span>
                      <span className="min-w-0">{s.replace(/: $/, "…")}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => <MessageView key={m.id} message={m} />)}
            {sending && (
              <div className="flex items-center gap-3 text-[13px] text-muted">
                <div className="flex size-7 items-center justify-center rounded-lg bg-brand shadow-glow"><Spinner className="text-white!" /></div>
                Working on it…
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        <form onSubmit={send} className="px-4 pb-3 pt-2 sm:px-6 sm:pb-4">
          <div className="mx-auto max-w-3xl">
            {(links.length > 0 || upload) && (
              <div className="mb-2 flex flex-wrap gap-1.5">
                {links.map((l) => (
                  <span key={l.url} className="inline-flex items-center gap-1 rounded-full bg-primary-soft px-2.5 py-1 text-[12px] font-medium text-primary ring-1 ring-inset ring-primary/15">
                    <Link2 className="size-3" /> {platformName(l.platform)}
                  </span>
                ))}
                {upload && (
                  <span className="inline-flex min-w-40 items-center gap-2 rounded-full bg-surface px-2.5 py-1 text-[12px] shadow-xs ring-1 ring-inset ring-border">
                    <Paperclip className="size-3" /> <span className="max-w-40 truncate">{upload.name}</span>
                    {upload.assetId ? (
                      <span className="text-faint">{formatBytes(upload.size)}</span>
                    ) : (
                      <>
                        <span className="w-16"><ProgressBar value={upload.progress} /></span>
                        <span className="tabular-nums text-muted" aria-live="polite">
                          {Math.floor(upload.progress * 100)}% · {formatBytes(upload.size * upload.progress)} of {formatBytes(upload.size)}
                        </span>
                      </>
                    )}
                    <button type="button" aria-label={upload.assetId ? "Remove file" : "Cancel upload"} onClick={removeUpload}
                      className="rounded-full p-0.5 text-muted transition-colors hover:bg-surface-2 hover:text-text">
                      <X className="size-3" />
                    </button>
                  </span>
                )}
              </div>
            )}
            <div className="glass-strong flex items-end gap-2 rounded-2xl border p-2 transition-[border-color,box-shadow] focus-within:border-primary/50 focus-within:ring-4 focus-within:ring-primary/10">
              <button type="button" onClick={() => fileRef.current?.click()} aria-label="Attach a video, an audio file, a picture or a font" title="A video or audio file; a photo to write on; or your own font"
                className="rounded-xl p-2 text-muted transition-colors hover:bg-surface-2 hover:text-text">
                <Paperclip className="size-[18px]" />
              </button>
              <input ref={fileRef} type="file" hidden accept={MEDIA_ACCEPT}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
              <textarea ref={inputRef} rows={1} value={text} onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                placeholder={upload && PICTURE.test(upload.name) ? "What should I write on this picture?" : "Paste a link, attach a video or a photo, or ask me to change your clips…"}
                aria-label="Message the Brain"
                className="max-h-[200px] min-h-[40px] flex-1 resize-none bg-transparent px-1 py-2 text-[14px] text-text placeholder:text-faint focus:outline-none" />
              <Button type="submit" size="sm" className="size-9 rounded-xl px-0" aria-label="Send"
                disabled={(!text.trim() && !upload?.assetId) || sending || Boolean(upload && !upload.assetId)}>
                <ArrowUp className="size-4" />
              </Button>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 px-1">
              <label className="flex items-center gap-1.5 text-[12px] text-muted">
                <LayoutTemplate className="size-3.5" aria-hidden /> Template
                <select value={template} onChange={(e) => setTemplate(e.target.value)}
                  className="max-w-52 cursor-pointer rounded-md bg-transparent py-0.5 pr-1 font-medium text-text focus:outline-2 focus:outline-primary">
                  <option value="">{templates?.current ? "As chosen in Templates" : "None"}</option>
                  <option value="auto">Auto</option>
                  {(templates?.templates ?? []).map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
                  {templates?.current && <option value="none">No template</option>}
                </select>
              </label>
              <Link href="/templates" className="text-[12px] text-primary hover:underline">See them all</Link>
              {place?.managed && (
                <Link href="/settings#storage" title={place.path ?? place.message}
                  className={clsx("ml-auto flex min-w-0 items-center gap-1.5 text-[12px] hover:underline", !place.ok || place.low ? "font-medium text-danger" : "text-muted")}>
                  <HardDrive className="size-3.5 shrink-0" aria-hidden />
                  {place.ok
                    ? <span className="truncate">{place.default ? "Saved on this PC" : `Saved in ${place.path}`}{place.free_gb !== null && `, ${place.low ? "only " : ""}${place.free_gb} GB free`}</span>
                    : <span>The drive for your videos isn&apos;t connected</span>}
                </Link>
              )}
            </div>
            <p className="mt-2 text-center text-[11px] text-faint">Links are processed only through access you're authorized to use. Uploads are optional.</p>
          </div>
        </form>
      </section>
    </div>
  );
}
