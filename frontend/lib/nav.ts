import { BarChart3, Bot, Brain, CalendarClock, Clapperboard, GraduationCap, Info, ListChecks, Palette, Rocket, Settings, Wand2 } from "lucide-react";

/** Every page in the menu, in menu order (the sidebar and the Ctrl+K command bar). */
export const NAV = [
  { href: "/", label: "Brain Chat", icon: Brain, keywords: "chat ask make shorts link upload" },
  { href: "/dashboard", label: "Dashboard", icon: BarChart3, keywords: "overview stats emergency" },
  { href: "/today", label: "What happened today", icon: ListChecks, keywords: "report posted failed today" },
  { href: "/videos", label: "My Videos", icon: Clapperboard, keywords: "projects clips library" },
  { href: "/schedule", label: "Schedule", icon: CalendarClock, keywords: "calendar posts publish later" },
  { href: "/autopilot", label: "Full automation", icon: Rocket, keywords: "autopilot trends automatic" },
  { href: "/connections", label: "AI Connections", icon: Bot, keywords: "models ollama api key llm" },
  { href: "/skills", label: "Skills", icon: Wand2, keywords: "rules house style" },
  { href: "/learning", label: "Learning Center", icon: GraduationCap, keywords: "memory findings analytics retention" },
  { href: "/appearance", label: "Customize theme", icon: Palette, keywords: "appearance look colours wallpaper font" },
  { href: "/settings", label: "Settings", icon: Settings, keywords: "preferences options" },
  { href: "/about", label: "About", icon: Info, keywords: "version founders" },
];

/** The sections of Settings (their ids are the page's anchors). */
export const SETTINGS_SECTIONS = [
  { id: "publishing", label: "Publishing", keywords: "privacy platforms per day time zone tiktok youtube" },
  { id: "connections", label: "Accounts", keywords: "connect youtube instagram tiktok facebook pinterest sign in" },
  { id: "sources", label: "Sources", keywords: "public downloads yt-dlp downloader links" },
  { id: "clips", label: "Clips & editing", keywords: "length captions silence filler speech model urdu language" },
  { id: "editorial", label: "Editorial modes", keywords: "perfect 30 funny chapters" },
  { id: "visual", label: "Visual editing", keywords: "b-roll motion pacing split screen" },
  { id: "brand", label: "Brand", keywords: "watermark colour channel name" },
  { id: "live", label: "Live streams", keywords: "rtmp stream key" },
  { id: "library", label: "Media library", keywords: "music images watermark files" },
  { id: "automation", label: "Automation & safety", keywords: "pause emergency stop integrations" },
  { id: "security", label: "Account & security", keywords: "password users roles" },
  { id: "data", label: "Your data", keywords: "backup delete export" },
  { id: "advanced", label: "Advanced", keywords: "updates notifications clipboard diagnostics error report" },
];
