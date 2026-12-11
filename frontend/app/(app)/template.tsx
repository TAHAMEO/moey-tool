/** Every page in the app arrives with a short Apple-style rise (app/theme-apple.css; off with "reduce motion"). */
export default function Template({ children }: { children: React.ReactNode }) {
  return <div className="animate-page-in">{children}</div>;
}
