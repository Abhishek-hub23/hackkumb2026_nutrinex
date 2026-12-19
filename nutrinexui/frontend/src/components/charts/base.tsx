import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";

export const C = { ink: "#1D1D1F", soft: "#5F6065", grid: "#EAEAEE", axis: "#C6C6CC", accent: "rgb(var(--accent))", orange: "#F47230", grey: "#B9BAC1", green: "#2E7D32", amber: "#F2A600", red: "#C62828" };
/** Clones are coloured by role and always labelled by name, so colour is never the only cue. */
export const roleColor = (role: string) => (role === "trunk" ? "#2E7D32" : role === "branch" ? "#F47230" : "#F2A600");

export type Tip = { x: number; y: number; body: ReactNode } | null;
export interface PlotApi { w: number; tip: (body: ReactNode) => { onPointerMove: (e: PointerEvent) => void; onPointerLeave: () => void }; show: (e: PointerEvent, body: ReactNode) => void; hide: () => void }

/** Measures its width so charts draw in real pixels and text never scales, and hosts the tooltip. */
export function Plot({ height, label, children }: { height: number; label: string; children: (p: PlotApi) => ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  const [t, setT] = useState<Tip>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => e.contentRect.width > 0 && setW(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const show = (e: PointerEvent, body: ReactNode) => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setT({ x: e.clientX - r.left, y: e.clientY - r.top, body });
  };
  const hide = () => setT(null);
  return (
    <div ref={ref} className="relative w-full">
      <svg width={w} height={height} role="img" aria-label={label} className="block overflow-visible" onPointerLeave={hide}>
        {children({ w, show, hide, tip: (body) => ({ onPointerMove: (e) => show(e, body), onPointerLeave: hide }) })}
      </svg>
      {t && (
        <div className="pointer-events-none absolute z-20 w-max max-w-[240px] rounded-xl bg-ink px-3 py-2 text-[13px] leading-snug text-white shadow-lg"
          style={{ left: Math.min(Math.max(t.x, 80), Math.max(w - 80, 80)), top: t.y - 12, transform: "translate(-50%,-100%)" }}>{t.body}</div>
      )}
    </div>
  );
}

export const T = ({ x, y, children, anchor = "start", size = 13, fill = C.soft, weight }: { x: number; y: number; children: ReactNode; anchor?: "start" | "middle" | "end"; size?: number; fill?: string; weight?: number }) => (
  <text x={x} y={y} textAnchor={anchor} fontSize={size} fill={fill} fontWeight={weight} style={{ fontVariantNumeric: "tabular-nums" }}>{children}</text>
);
export const Swatch = ({ color, line }: { color: string; line?: boolean }) => <span aria-hidden className={line ? "inline-block h-0.5 w-4 rounded" : "inline-block h-2.5 w-2.5 rounded-[3px]"} style={{ background: color }} />;
export const Legend = ({ items }: { items: { label: string; color: string; line?: boolean }[] }) => (
  <div className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-soft">{items.map((i) => <span key={i.label} className="inline-flex items-center gap-1.5"><Swatch color={i.color} line={i.line} />{i.label}</span>)}</div>
);
/** A column with a rounded top and a square foot. */
export const column = (x: number, y: number, w: number, h: number, r = 4) => {
  const k = Math.min(r, w / 2, h);
  return `M${x} ${y + h}V${y + k}Q${x} ${y} ${x + k} ${y}H${x + w - k}Q${x + w} ${y} ${x + w} ${y + k}V${y + h}Z`;
};
