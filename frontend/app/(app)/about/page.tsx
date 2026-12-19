"use client";

import {
  Brain, ClipboardCheck, Clock, Coins, Cpu, Eye, Film, Heart, Languages, Lightbulb, ListChecks, Palette, Repeat, Rocket,
  Scissors, Send, ShieldCheck, Sparkles, Target, TrendingUp, Zap,
} from "lucide-react";
import type { ReactNode } from "react";
import { BrandMark } from "@/components/brand";
import { Card, LinkButton } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import abdulAhad from "./founders/abdul-ahad.jpg";
import tahaAmin from "./founders/taha-amin.jpg";

type About = { name: string; version: string; creators: string[]; description: string; computer: string; python: string };

/** The people behind CLIPFORGE, shown even before the server answers. */
const FOUNDERS = ["Abdul Ahad", "Taha Amin"];

/** Their pictures (bundled with the app, so they show without a network). */
const PHOTOS: Record<string, string> = { "Abdul Ahad": abdulAhad.src, "Taha Amin": tahaAmin.src };

const WHY_USE = [
  { icon: Scissors, title: "One video in, a week of Shorts out",
    text: "CLIPFORGE finds the strongest moments, cuts them to vertical, adds captions, titles and covers — in minutes, not evenings." },
  { icon: Coins, title: "Zero editing bills",
    text: "Transcription, editing and rendering run on your own computer. No per-minute fees, no editor on payroll, no subscription that grows with you." },
  { icon: Send, title: "Post everywhere at once",
    text: "YouTube Shorts, Instagram Reels, TikTok, Facebook and Pinterest — scheduled to the minute, on several accounts." },
  { icon: TrendingUp, title: "Gets sharper every week",
    text: "It reads your real numbers, learns which hooks, lengths and times win, and leans into them." },
  { icon: Languages, title: "Speaks your audience's language",
    text: "English, Urdu and Hindi — accurate captions, right-to-left Urdu, the fonts done right." },
  { icon: ShieldCheck, title: "Yours, and private",
    text: "Your videos, keys and accounts stay on your machine. Nothing is posted without your OK unless you say so." },
];

/** 0.7.30: the story of why CLIPFORGE exists, told in four short chapters. */
const STORY = [
  { when: "The problem", title: "Great moments, buried",
    text: "Every creator has a hard drive full of them: the line that made the room laugh, the answer that changed "
      + "someone's mind, the story that ends with a gasp. They sit inside two-hour recordings nobody has time to "
      + "cut. The best part of the work never reaches the people it was made for." },
  { when: "The wall", title: "Talent wasn't the limit. Time was.",
    text: "Editing one Short takes an evening: find the moment, cut it, frame it, caption every word, write a title, "
      + "post it five times. Editors are expensive, clipping sites charge by the minute and keep your videos. So "
      + "most voices stay small, not because they have nothing to say, but because they can't afford the hours." },
  { when: "The spark", title: "What if the studio came to you?",
    text: "A studio that lives on your own computer: it watches the whole video, finds the moments worth sharing, "
      + "edits them the way the best editors do, and posts them while you sleep. No bills per clip. No "
      + "uploading your life to someone else's server. That was the idea that became CLIPFORGE." },
  { when: "Today", title: "One chat. A whole team.",
    text: "Drop in a link or a file and CLIPFORGE does what a team used to: picks, cuts, frames, captions, adds "
      + "sound and motion, writes titles and publishes. Every version learns more from editors and from your own "
      + "numbers, so your clips get better while you get back to creating." },
];

/** 0.7.50: how one Short is made, step by step. */
const PIPELINE = [
  { icon: Eye, title: "Watch", text: "Hears every word, sees every face and scene change, and notices laughs and reactions." },
  { icon: ListChecks, title: "Plan", text: "Picks the moments, then writes each clip's plan: its hook, its beats, its payoff, its risks." },
  { icon: ClipboardCheck, title: "Review", text: "A second pass checks the plan like a senior editor would, and fixes what falls short." },
  { icon: Scissors, title: "Edit", text: "Cuts on the waveform, frames the speaker, captions every word, moves the camera with intent." },
  { icon: Palette, title: "Polish", text: "Corrects the colour, cleans the voice, adds sound, motion and cut-aways where they help." },
  { icon: Send, title: "Publish and learn", text: "Posts at the right hour, reads what worked, and edits the next one better." },
];

/** 0.7.50: the open-source work CLIPFORGE stands on. */
const CREDITS = ["FFmpeg", "faster-whisper", "MediaPipe", "PostgreSQL", "Redis", "Next.js", "FastAPI", "LangGraph",
  "Noto Emoji (Google)", "Kenney sound packs", "Google Fonts", "PySceneDetect", "yt-dlp"];

/** 0.7.50: what CLIPFORGE promises, in plain words. */
const PROMISES = [
  { title: "Your work stays yours", text: "Videos, keys and accounts live on your computer. Nothing is uploaded to us." },
  { title: "Honest by design", text: "Scores are estimates, not view predictions. When something can't be done, it says so and why." },
  { title: "Respect for creators", text: "It never gets around a platform's protections, and it credits and asks before clipping other people's work." },
  { title: "You stay in charge", text: "Every automatic choice can be seen, explained and changed — down to one clip." },
];

const GOALS = [
  { icon: Target, title: "Make every creator a full studio",
    text: "What used to take an editor, a copywriter and a social media manager — one person, one click." },
  { icon: Brain, title: "Local AI that edits like a pro",
    text: "Smarter cuts, hooks and pacing from free models that run on your own PC, getting better with every release." },
  { icon: Repeat, title: "Content that never stops",
    text: "Full automation that turns your library and the day's trends into a steady stream of posts across every platform." },
  { icon: Rocket, title: "Built to grow with you",
    text: "More platforms, more languages, teams and agencies — the same simple chat at the centre of it all." },
];

export default function AboutPage() {
  const { data } = useResource<About>("/about");
  const founders = data?.creators?.length ? data.creators : FOUNDERS;

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      {/* ------------------------------------------------------------ hero */}
      <section className="flex flex-col items-center text-center">
        <div className="relative">
          <div className="absolute inset-0 -z-10 scale-150 rounded-full bg-brand opacity-25 blur-3xl" aria-hidden />
          <BrandMark className="animate-float size-24 sm:size-28" />
        </div>
        <p className="mt-6 text-[13px] font-semibold uppercase tracking-[0.18em] text-primary">
          CLIPFORGE{data?.version && <span className="ml-2 font-medium normal-case tracking-normal text-faint">version {data.version}</span>}
        </p>
        <h1 className="mt-3 max-w-3xl text-[36px] font-bold leading-[1.05] sm:text-[56px]">
          Your always‑on <span className="text-gradient">content money machine</span>.
        </h1>
        <p className="mt-5 max-w-2xl text-[17px] leading-relaxed text-muted">
          Drop in one long video. Walk away with a week of Shorts, Reels and TikToks — edited, captioned, titled and
          scheduled, while you get on with making the next one.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <LinkButton href="/" size="lg" icon={<Sparkles className="size-4" />}>Start making Shorts</LinkButton>
          <LinkButton href="/start" size="lg" variant="secondary">Get started guide</LinkButton>
        </div>
      </section>

      {/* ------------------------------------------------------------ founders */}
      <section className="mt-20">
        <SectionTitle eyebrow="The founders" title="Built by creators, for creators" />
        <div className="stagger grid gap-4 sm:grid-cols-2">
          {founders.map((name) => (
            <Card key={name} className="flex items-center gap-5 p-6">
              {PHOTOS[name] ? (
                <span className="shrink-0 rounded-full bg-brand p-[3px] shadow-glow">
                  <span className="block rounded-full bg-surface p-[3px]">
                    {/* eslint-disable-next-line @next/next/no-img-element -- a small bundled picture */}
                    <img src={PHOTOS[name]} alt={name} width={80} height={80} className="size-20 rounded-full object-cover" />
                  </span>
                </span>
              ) : (
                <span className="flex size-20 shrink-0 items-center justify-center rounded-full bg-brand text-xl font-semibold text-white shadow-glow" aria-hidden>
                  {initials(name)}
                </span>
              )}
              <div className="min-w-0">
                <p className="text-xl font-semibold tracking-tight">{name}</p>
                <p className="text-[14px] font-medium text-primary">Founder, CLIPFORGE</p>
              </div>
            </Card>
          ))}
        </div>
        <p className="mx-auto mt-5 max-w-2xl text-center text-[15px] leading-relaxed text-muted">
          {founders.join(" and ")} started CLIPFORGE with one belief: the hardest part of growing online should be
          having something to say — not the hours of cutting, captioning and posting that come after it.
        </p>
      </section>

      {/* ------------------------------------------------------------ the story */}
      <section className="mt-20">
        <SectionTitle eyebrow="Our story" title="Why CLIPFORGE exists" />
        <ol className="stagger relative mx-auto max-w-3xl space-y-6 border-l border-border pl-8">
          {STORY.map((chapter, i) => (
            <li key={chapter.title} className="relative">
              <span className="absolute -left-[45px] top-1 grid size-7 place-items-center rounded-full bg-brand text-[12px] font-bold text-white shadow-glow">
                {i + 1}
              </span>
              <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-primary">{chapter.when}</p>
              <h3 className="mt-1 text-[20px] font-semibold leading-snug">{chapter.title}</h3>
              <p className="mt-2 text-[15px] leading-relaxed text-muted">{chapter.text}</p>
            </li>
          ))}
        </ol>
        <Card className="mx-auto mt-8 max-w-3xl p-6 text-center">
          <p className="text-[18px] font-semibold leading-snug">
            Somewhere, someone needs to hear what you already said. <span className="text-gradient">Let&apos;s get it to them.</span>
          </p>
        </Card>
      </section>

      {/* ------------------------------------------------------------ how it works */}
      <section className="mt-20">
        <SectionTitle eyebrow="How a Short is made" title="Watch, plan, review — then edit" />
        <ol className="stagger grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {PIPELINE.map(({ icon: Icon, title, text }, i) => (
            <li key={title}>
              <Card className="h-full p-6">
                <div className="flex items-center gap-3">
                  <IconBadge><Icon className="size-5" /></IconBadge>
                  <span className="text-[12px] font-semibold uppercase tracking-[0.16em] text-faint">Step {i + 1}</span>
                </div>
                <h3 className="mt-4 text-[17px] font-semibold">{title}</h3>
                <p className="mt-1.5 text-[14px] leading-relaxed text-muted">{text}</p>
              </Card>
            </li>
          ))}
        </ol>
      </section>

      {/* ------------------------------------------------------------ idea + why */}
      <section className="mt-20 grid gap-4 md:grid-cols-2">
        <Card className="p-7">
          <IconBadge><Lightbulb className="size-5" /></IconBadge>
          <h2 className="mt-4 text-[22px] font-semibold">The idea</h2>
          <p className="mt-3 text-[15px] leading-relaxed text-muted">
            Every podcast, stream, lesson and interview already holds dozens of great short videos. CLIPFORGE is one
            chat that finds them, edits them like a professional and puts them in front of your audience — on every
            platform, at the hour they are watching.
          </p>
        </Card>
        <Card className="p-7">
          <IconBadge><Heart className="size-5" /></IconBadge>
          <h2 className="mt-4 text-[22px] font-semibold">Why we built it</h2>
          <p className="mt-3 text-[15px] leading-relaxed text-muted">
            Short video is where attention — and income — is today, but making it is slow and expensive. Editors cost
            money, clipping tools charge by the minute and keep your videos on their servers. We wanted a studio that
            does the whole job, costs nothing per video, and stays on your own computer.
          </p>
        </Card>
      </section>

      {/* ------------------------------------------------------------ money machine */}
      <section className="mt-20">
        <Card className="relative overflow-hidden p-8 sm:p-12">
          <div className="absolute -right-24 -top-24 size-72 rounded-full bg-brand opacity-20 blur-3xl" aria-hidden />
          <div className="relative grid items-center gap-8 md:grid-cols-[1.3fr_1fr]">
            <div>
              <p className="text-[13px] font-semibold uppercase tracking-[0.18em] text-primary">The money machine</p>
              <h2 className="mt-3 text-[30px] font-bold leading-tight sm:text-[38px]">
                Your old videos are <span className="text-gradient">money you haven&apos;t collected yet</span>.
              </h2>
              <p className="mt-4 text-[15px] leading-relaxed text-muted">
                One hour of video can become 10–20 Shorts. Posted across five platforms, that is up to 100 chances to
                be discovered — from a single recording. More posts mean more reach, more followers and more ways to
                earn, while your editing bill stays at zero.
              </p>
            </div>
            <div className="stagger grid grid-cols-2 gap-3">
              <Metric icon={<Clock className="size-4" />} value="Minutes" label="not hours, per video" />
              <Metric icon={<Coins className="size-4" />} value="$0" label="editing cost per clip" />
              <Metric icon={<Send className="size-4" />} value="5" label="platforms from one chat" />
              <Metric icon={<Zap className="size-4" />} value="24/7" label="automation, if you want it" />
            </div>
          </div>
          <p className="relative mt-8 text-[12px] text-faint">
            What you earn depends on your content, your audience and each platform&apos;s programmes. CLIPFORGE multiplies
            your output; it can&apos;t promise income.
          </p>
        </Card>
      </section>

      {/* ------------------------------------------------------------ why use */}
      <section className="mt-20">
        <SectionTitle eyebrow="Why CLIPFORGE" title="Everything a short-video team does — in one app" />
        <div className="stagger grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {WHY_USE.map(({ icon: Icon, title, text }) => (
            <Card key={title} className="p-6">
              <IconBadge><Icon className="size-5" /></IconBadge>
              <h3 className="mt-4 text-[16px] font-semibold">{title}</h3>
              <p className="mt-1.5 text-[14px] leading-relaxed text-muted">{text}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------------------ goals */}
      <section className="mt-20">
        <SectionTitle eyebrow="Our goals" title="Where CLIPFORGE is going" />
        <div className="stagger grid gap-4 sm:grid-cols-2">
          {GOALS.map(({ icon: Icon, title, text }) => (
            <Card key={title} className="flex gap-4 p-6">
              <IconBadge><Icon className="size-5" /></IconBadge>
              <div>
                <h3 className="text-[16px] font-semibold">{title}</h3>
                <p className="mt-1.5 text-[14px] leading-relaxed text-muted">{text}</p>
              </div>
            </Card>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------------------ promises */}
      <section className="mt-20">
        <SectionTitle eyebrow="Our promise" title="What you can count on" />
        <div className="stagger grid gap-4 sm:grid-cols-2">
          {PROMISES.map((p) => (
            <Card key={p.title} className="flex gap-4 p-6">
              <IconBadge><ShieldCheck className="size-5" /></IconBadge>
              <div>
                <h3 className="text-[16px] font-semibold">{p.title}</h3>
                <p className="mt-1.5 text-[14px] leading-relaxed text-muted">{p.text}</p>
              </div>
            </Card>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------------------ open source */}
      <section className="mt-20 text-center">
        <SectionTitle eyebrow="Standing on giants" title="Built with open-source software" />
        <p className="mx-auto max-w-2xl text-[15px] leading-relaxed text-muted">
          CLIPFORGE is possible because thousands of people shared their work. Thank you to every one of them.
        </p>
        <div className="mx-auto mt-6 flex max-w-3xl flex-wrap justify-center gap-2">
          {CREDITS.map((c) => (
            <span key={c} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1.5 text-[13px]">
              <Film className="size-3.5 text-primary" aria-hidden />{c}
            </span>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------------------ the details */}
      <section className="mt-20 border-t border-border pt-8 text-center text-[12px] leading-relaxed text-faint">
        <p className="flex items-center justify-center gap-1.5">
          <Cpu className="size-3.5" aria-hidden />
          {data ? <>CLIPFORGE {data.version} · {data.computer} · Python {data.python}</> : <>CLIPFORGE</>}
        </p>
        <p className="mx-auto mt-2 max-w-2xl">
          Your videos, keys and accounts stay on this computer. CLIPFORGE uses open-source parts (FFmpeg, PostgreSQL,
          faster-whisper and others); their licences are in THIRD_PARTY_NOTICES.md in the installation folder.
        </p>
        <p className="mt-2">Made with care by {founders.join(" and ")}.</p>
      </section>
    </div>
  );
}

function SectionTitle({ eyebrow, title }: { eyebrow: string; title: string }) {
  return (
    <div className="mb-8 text-center">
      <p className="text-[13px] font-semibold uppercase tracking-[0.18em] text-primary">{eyebrow}</p>
      <h2 className="mt-2 text-[28px] font-bold leading-tight sm:text-[34px]">{title}</h2>
    </div>
  );
}

function IconBadge({ children }: { children: ReactNode }) {
  return (
    <span className="flex size-11 shrink-0 items-center justify-center rounded-[14px] bg-primary-soft text-primary" aria-hidden>
      {children}
    </span>
  );
}

function Metric({ icon, value, label }: { icon: ReactNode; value: string; label: string }) {
  return (
    <div className="glass rounded-2xl border p-4">
      <span className="flex items-center gap-1.5 text-primary">{icon}</span>
      <p className="mt-2 text-[22px] font-bold tracking-tight tabular-nums">{value}</p>
      <p className="text-[12px] text-muted">{label}</p>
    </div>
  );
}

/** "Abdul Ahad" → "AA". */
function initials(name: string): string {
  const words = name.split(/\s+/).filter(Boolean);
  return ((words[0]?.[0] ?? "") + (words.length > 1 ? words[words.length - 1][0] : "")).toUpperCase() || "?";
}
