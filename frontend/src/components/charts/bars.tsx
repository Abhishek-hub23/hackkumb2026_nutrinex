import type { ReactNode } from "react";
import { cx } from "../ui";
import { C, column, Plot, T } from "./base";

/** Ranked horizontal bars in plain HTML, so long names wrap instead of clipping. */
export function BarList({ rows, max, format, color = C.accent }: { rows: { key: string; label: ReactNode; value: number; note?: ReactNode; muted?: boolean }[]; max?: number; format: (v: number) => string; color?: string }) {
  const top = max ?? Math.max(...rows.map((r) => r.value), 1e-9);
  return (
    <ul className="space-y-3.5">
      {rows.map((r) => (
        <li key={r.key} className={cx(r.muted && "opacity-55")}>
          <div className="flex items-baseline justify-between gap-3 text-[15px]"><span>{r.label}</span><span className="num shrink-0 font-medium">{format(r.value)}</span></div>
          <div className="mt-1.5 h-2 rounded-r-full bg-ink/[0.05]"><div className="h-2 rounded-r-full" style={{ width: `${Math.max(0, Math.min(1, r.value / top)) * 100}%`, background: color }} /></div>
          {r.note && <div className="mt-1 text-[13px] text-soft">{r.note}</div>}
        </li>
      ))}
    </ul>
  );
}

export const PART_COLORS = ["#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#B9BAC1"];
/** One whole split into parts, with a legend in the same order. */
export function PartsBar({ parts, format }: { parts: { label: string; value: number }[]; format: (v: number) => string }) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  return (
    <div>
      <div className="flex h-7 gap-0.5" role="img" aria-label={parts.map((p) => `${p.label} ${format(p.value)}`).join(", ")}>
        {parts.filter((p) => p.value > 0).map((p) => <div key={p.label} title={`${p.label}: ${format(p.value)}`} className="rounded" style={{ flex: `${p.value / total} 1 0`, minWidth: 2, background: PART_COLORS[parts.indexOf(p) % 6] }} />)}
      </div>
      <ul className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-[14px] sm:grid-cols-3">
        {parts.map((p, i) => <li key={p.label} className="flex items-center gap-2"><span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: PART_COLORS[i % 6] }} /><span className="truncate">{p.label}</span><span className="num ml-auto text-soft">{format(p.value)}</span></li>)}
      </ul>
    </div>
  );
}

/** Columns over equal bins, with an optional named reference line. */
export function HistogramPlot({ counts, range, mark, unit, height = 190, format = (v: number) => v.toFixed(2) }: { counts: number[]; range: [number, number]; mark?: { at: number; label: string }; unit: string; height?: number; format?: (v: number) => string }) {
  const max = Math.max(1, ...counts), top = 26, base = height - 24, L = 38;
  const at = (i: number) => range[0] + (i / counts.length) * (range[1] - range[0]);
  return (
    <Plot height={height} label={`Distribution of ${unit}. The tallest bin holds ${max}.`}>
      {({ w, tip }) => {
        const bw = (w - L) / counts.length, X = (v: number) => L + ((v - range[0]) / (range[1] - range[0])) * (w - L);
        const right = mark ? X(mark.at) > w * 0.6 : false;
        return (
          <>
            {[0.5, 1].map((f) => <g key={f}><line x1={L} x2={w} y1={base - f * (base - top)} y2={base - f * (base - top)} stroke={C.grid} /><T x={L - 8} y={base - f * (base - top) + 4} anchor="end" size={12}>{int0(max * f)}</T></g>)}
            {counts.map((v, i) => {
              const h = (v / max) * (base - top);
              return <g key={i} {...tip(<><b>{int0(v)}</b><br />{format(at(i))} to {format(at(i + 1))}</>)}><rect x={L + i * bw} y={top} width={bw} height={base - top} fill="transparent" />{v > 0 && <path d={column(L + i * bw + 1, base - h, Math.min(bw - 2, 24), h)} fill={C.accent} />}</g>;
            })}
            <line x1={L} x2={w} y1={base} y2={base} stroke={C.axis} />
            <T x={L} y={height - 6} size={12}>{format(range[0])}</T><T x={(L + w) / 2} y={height - 6} anchor="middle" size={12}>{unit}</T><T x={w} y={height - 6} anchor="end" size={12}>{format(range[1])}</T>
            {mark && <g><line x1={X(mark.at)} x2={X(mark.at)} y1={14} y2={base} stroke={C.soft} strokeWidth={1.5} strokeDasharray="6 4" /><T x={X(mark.at) + (right ? -6 : 6)} y={14} size={12} anchor={right ? "end" : "start"}>{mark.label}</T></g>}
          </>
        );
      }}
    </Plot>
  );
}
const int0 = (v: number) => Math.round(v).toLocaleString("en-IN");

/** Two arms per row joined by a line. The gap is the message. */
export function Dumbbell({ rows, min, max, names }: { rows: { label: string; a: number; b: number }[]; min: number; max: number; names: [string, string] }) {
  const rowH = 34, H = rows.length * rowH + 28, L = 68, R = 12;
  return (
    <Plot height={H} label={rows.map((r) => `${r.label}: ${names[0]} ${r.a.toFixed(3)}, ${names[1]} ${r.b.toFixed(3)}`).join(". ")}>
      {({ w, tip }) => {
        const X = (v: number) => L + ((v - min) / (max - min)) * (w - L - R);
        const ticks = [min, (min + max) / 2, max];
        return (
          <>
            {ticks.map((t) => <g key={t}><line x1={X(t)} x2={X(t)} y1={4} y2={H - 24} stroke={C.grid} /><T x={X(t)} y={H - 6} anchor="middle" size={12}>{t.toFixed(2)}</T></g>)}
            {rows.map((r, i) => {
              const y = i * rowH + 20;
              return (
                <g key={r.label} {...tip(<><b>{r.label}</b><br />{names[0]} {r.a.toFixed(3)}<br />{names[1]} {r.b.toFixed(3)}</>)}>
                  <rect x={0} y={y - rowH / 2} width={w} height={rowH} fill="transparent" />
                  <T x={0} y={y + 4}>{r.label}</T>
                  <line x1={X(r.a)} x2={X(r.b)} y1={y} y2={y} stroke={C.axis} strokeWidth={2} />
                  <circle cx={X(r.a)} cy={y} r={6} fill={C.grey} stroke="#fff" strokeWidth={2} /><circle cx={X(r.b)} cy={y} r={7} fill={C.accent} stroke="#fff" strokeWidth={2} />
                </g>
              );
            })}
          </>
        );
      }}
    </Plot>
  );
}

export function Ring({ value, size = 120, children, label }: { value: number | null; size?: number; children?: ReactNode; label: string }) {
  const r = size / 2 - 6, c = 2 * Math.PI * r;
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg width={size} height={size} className="-rotate-90"><circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={C.accent} strokeOpacity={0.14} strokeWidth={10} />
        {value !== null && value > 0 && <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={C.accent} strokeWidth={10} strokeLinecap="round" strokeDasharray={`${c * Math.min(value, 1)} ${c}`} />}</svg>
      <div className="absolute inset-0 grid place-items-center text-center">{children}</div>
    </div>
  );
}

const STAGES = [["ingest_ms", "Ingest"], ["signatures_ms", "Signatures"], ["clonal_ms", "Clonal"], ["pathways_ms", "Pathways"], ["evidence_ms", "Evidence"], ["therapy_ms", "Therapy"]] as const;
export const timingParts = (t: Record<(typeof STAGES)[number][0], number>) => STAGES.map(([k, label]) => ({ label, value: t[k] }));
/** Stages laid end to end, the way they ran. */
export function TimingsBar({ timings }: { timings: Parameters<typeof timingParts>[0] }) {
  const parts = timingParts(timings), total = parts.reduce((a, p) => a + p.value, 0) || 1, H = parts.length * 30 + 4;
  return (
    <Plot height={H} label={parts.map((p) => `${p.label} ${p.value.toFixed(0)} ms`).join(", ")}>
      {({ w, tip }) => {
        const L = 88, R = 64; let acc = 0;
        return parts.map((p, i) => {
          const x = L + (acc / total) * (w - L - R), bw = Math.max((p.value / total) * (w - L - R), 2), y = i * 30; acc += p.value;
          return <g key={p.label} {...tip(<><b>{p.label}</b><br />{p.value.toFixed(1)} ms, {((p.value / total) * 100).toFixed(1)}%</>)}><rect x={0} y={y} width={w} height={30} fill="transparent" /><T x={0} y={y + 18}>{p.label}</T><rect x={x} y={y + 7} width={bw} height={14} rx={4} fill={C.accent} /><T x={x + bw + 8} y={y + 18} fill={C.ink}>{p.value < 1 ? "<1" : p.value.toFixed(0)} ms</T></g>;
        });
      }}
    </Plot>
  );
}
