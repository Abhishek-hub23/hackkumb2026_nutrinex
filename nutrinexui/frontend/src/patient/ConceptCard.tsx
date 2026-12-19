import { MotionConfig, useInView, useReducedMotion } from "framer-motion";
import { Pause, Play } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { Disclosure } from "../components/ui";
import { en } from "../i18n/en";
import { Animation, animationLabel, type AnimationName } from "./animations";

/** A looping picture. Plays while on screen; starts paused for people who prefer less motion. */
export function MiniFilm({ name, size = 96 }: { name: AnimationName; size?: number }) {
  const reduced = useReducedMotion(), ref = useRef<HTMLDivElement>(null), inView = useInView(ref);
  const [choice, setChoice] = useState<boolean | null>(null);
  const playing = choice ?? !reduced;
  return (
    <div ref={ref} className="group relative shrink-0" style={{ width: size, height: size }}>
      <div role="img" aria-label={animationLabel(name)} className="h-full w-full"><MotionConfig reducedMotion="never"><Animation name={name} on={playing && inView} /></MotionConfig></div>
      <button type="button" onClick={() => setChoice(!playing)} aria-label={playing ? "Pause animation" : "Play animation"}
        className={`absolute -bottom-2 -right-2 grid h-8 w-8 place-items-center rounded-full border border-line bg-white text-soft transition-opacity focus-visible:opacity-100 group-hover:opacity-100 ${playing ? "opacity-0 [@media(hover:none)]:opacity-60" : ""}`}>{playing ? <Pause size={13} /> : <Play size={13} />}</button>
    </div>
  );
}

export function ConceptCard({ animation, title, children, you, more, share }: { animation: AnimationName; title: string; children: ReactNode; you?: string; more?: ReactNode; share?: { value: number; label: string } }) {
  return (
    <article className="flex flex-col gap-5 border-b border-line py-9 last:border-0 sm:flex-row sm:gap-8">
      <MiniFilm name={animation} />
      <div className="min-w-0 flex-1">
        <h2 className="text-[21px] font-semibold leading-snug">{title}</h2>
        <div className="mt-2 leading-relaxed text-ink/85">{children}</div>
        {share && <div className="mt-4"><div className="h-2.5 rounded-r-full bg-accent/15" aria-hidden><div className="h-2.5 rounded-r-full bg-accent" style={{ width: `${Math.min(share.value, 100)}%` }} /></div><p className="mt-1.5 text-[15px] text-soft">{share.label}</p></div>}
        {you && <p className="mt-4 rounded-xl bg-accent/[0.08] px-4 py-3"><span className="block text-[14px] font-semibold text-accent">{en.forYou}</span>{you}</p>}
        {more && <div className="mt-4"><Disclosure label={en.learnMore}><div className="text-[15px] text-soft">{more}</div></Disclosure></div>}
      </div>
    </article>
  );
}
